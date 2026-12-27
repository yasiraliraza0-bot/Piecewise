"""Magnet links, saved state, file selection and controls on top of TorrentManager."""
import ipaddress
import os
import re
import time
from urllib.parse import quote, urlsplit

import libtorrent as lt

from .storage import StorageError, check_disk_space, prepare_save_path, safe_join
from .torrent_manager import DuplicateTorrentError, TorrentManager, load_torrent_info


class Client(TorrentManager):
    def __init__(self, session_manager, save_path, state_dir):
        super().__init__(session_manager, save_path)
        self.state_dir = prepare_save_path(state_dir)
        self.choosing = set()
        self.messages = []  # warnings for the UI to show
        self.notices = []  # tray notifications
        self._pending = set()
        self.sm.events.subscribe("resume_data_ready", self._write_resume)
        self.sm.events.subscribe("metadata_received", self._on_metadata)
        self._restore()

    def _resume_path(self, key):
        return os.path.join(self.state_dir, key + ".resume")

    def _restore(self):
        for name in os.listdir(self.state_dir):
            if not name.endswith(".resume"):
                continue
            key = name[:-len(".resume")]
            try:
                with open(self._resume_path(key), "rb") as f:
                    params = lt.read_resume_data(f.read())
                if params.flags & lt.torrent_flags.upload_mode:
                    self.choosing.add(key)
                self._handles[key] = self.sm.session.add_torrent(params)
            except (OSError, RuntimeError) as exc:
                self.messages.append(f"Couldn't restore {name}: {exc}")

    def _add(self, params, key):
        if key in self._handles:
            raise DuplicateTorrentError("That torrent is already in the list.")
        self._handles[key] = self.sm.session.add_torrent(params)
        self.request_save(key)

    def add_torrent_file(self, path, save_path=None):
        info = load_torrent_info(path)
        target = prepare_save_path(save_path or self.default_save_path)
        check_disk_space(target, info.total_size())
        params = lt.add_torrent_params()
        params.ti, params.save_path = info, target
        self._add(params, str(info.info_hashes().get_best()))

    def add_magnet(self, uri, ask=False):
        try:
            params = lt.parse_magnet_uri(uri.strip())
        except RuntimeError as exc:
            raise ValueError(f"Invalid magnet link: {exc}") from exc
        params.save_path = self.default_save_path
        key = str(params.info_hashes.get_best())
        if ask:  # fetch the file list, download nothing until the user chooses
            flags = lt.torrent_flags
            params.flags = (params.flags | flags.upload_mode) & ~(flags.auto_managed | flags.paused)
        self._add(params, key)
        if ask:
            self.choosing.add(key)

    def _on_metadata(self, handle):
        key = str(handle.info_hashes().get_best())
        if key not in self._handles:
            return
        if key in self.choosing:
            return self.request_save(key)
        try:
            check_disk_space(handle.status().save_path, handle.torrent_file().total_size())
        except StorageError as exc:
            self.pause(key)
            self.messages.append(str(exc))
        self.request_save(key)

    def pause(self, key):
        handle = self._handles[key]
        # Without this, libtorrent's queue manager un-pauses the torrent.
        handle.unset_flags(lt.torrent_flags.auto_managed)
        handle.pause()
        self.request_save(key)

    def resume(self, key):
        handle = self._handles[key]
        handle.clear_error()
        handle.set_flags(lt.torrent_flags.auto_managed)
        handle.resume()
        self.request_save(key)

    def remove(self, key):
        super().remove(key)
        self.choosing.discard(key)
        if os.path.exists(self._resume_path(key)):
            os.remove(self._resume_path(key))

    def files(self, key):
        handle = self._handles[key]
        if not handle.status().has_metadata:
            return []
        fs = handle.torrent_file().files()
        priorities = handle.get_file_priorities()
        return [(fs.file_path(i), fs.file_size(i), i >= len(priorities) or priorities[i] > 0)
                for i in range(fs.num_files())]

    def set_file(self, key, index, wanted):
        self._handles[key].file_priority(index, 4 if wanted else 0)
        self.request_save(key)

    def set_limits(self, down_kib, up_kib):
        self.sm.session.apply_settings({
            "download_rate_limit": down_kib * 1024,
            "upload_rate_limit": up_kib * 1024,
        })

    def request_save(self, key):
        self._handles[key].save_resume_data(lt.torrent_handle.save_info_dict)

    def _write_resume(self, handle, params):
        if not handle.is_valid():
            return
        key = str(handle.info_hashes().get_best())
        if key in self._handles:
            temp = self._resume_path(key) + ".tmp"
            with open(temp, "wb") as f:
                f.write(lt.write_resume_data_buf(params))
            os.replace(temp, self._resume_path(key))  # atomic: never half-written
        self._pending.discard(key)

    def save_all(self, wait=False):
        for key in list(self._handles):
            if wait:
                self._pending.add(key)
            self.request_save(key)
        deadline = time.monotonic() + 10
        while wait and self._pending and time.monotonic() < deadline:
            time.sleep(0.05)

    def call(self, key, name):
        """force_recheck, force_reannounce, queue_position_up / _down."""
        getattr(self._handles[key], name)()

    def force_start(self, key):
        handle = self._handles[key]
        handle.unset_flags(lt.torrent_flags.auto_managed)  # bypass the queue
        handle.resume()
        self.request_save(key)

    def toggle_sequential(self, key):
        handle, flag = self._handles[key], lt.torrent_flags.sequential_download
        (handle.unset_flags if handle.flags() & flag else handle.set_flags)(flag)
        self.request_save(key)

    def move_data(self, key, folder):
        # Never overwrite files that already exist at the destination.
        self._handles[key].move_storage(prepare_save_path(folder), lt.move_flags_t.fail_if_exist)
        self.request_save(key)

    def delete(self, key):
        self.choosing.discard(key)
        self.sm.session.remove_torrent(self._handles.pop(key), getattr(lt.session, "delete_files", 1))
        if os.path.exists(self._resume_path(key)):
            os.remove(self._resume_path(key))

    def limit(self, key, down_kib, up_kib):
        self._handles[key].set_download_limit(down_kib * 1024)
        self._handles[key].set_upload_limit(up_kib * 1024)
        self.request_save(key)

    def add_tracker(self, key, url):
        self._handles[key].add_tracker({"url": url, "tier": 0})
        self.request_save(key)

    def trackers(self, key):
        return [(t["url"], t["tier"]) if isinstance(t, dict) else (t.url, t.tier)
                for t in self._handles[key].trackers()]

    def peers(self, key):
        rows = []
        for p in self._handles[key].get_peer_info():
            name = p.client.decode(errors="replace") if isinstance(p.client, bytes) else p.client
            rows.append((f"{p.ip[0]}:{p.ip[1]}", name, f"{p.progress:.0%}",
                         f"{p.down_speed / 1024:.1f} KB/s", f"{p.up_speed / 1024:.1f} KB/s"))
        return rows

    def magnet(self, key):
        name = quote(self._handles[key].status().name)
        trackers = "".join("&tr=" + quote(url, safe="") for url, _ in self.trackers(key))
        return f"magnet:?xt=urn:btih:{key}&dn={name}{trackers}"

    def configure(self, p):
        port = p["port"]
        self.sm.session.apply_settings({
            "listen_interfaces": f"0.0.0.0:{port},[::]:{port}",
            "active_downloads": p["max_downloads"], "active_seeds": p["max_seeds"],
            "active_limit": p["max_downloads"] + p["max_seeds"],
            "enable_dht": p["dht"], "enable_lsd": p["lsd"],
            "enable_upnp": p["upnp"], "enable_natpmp": p["upnp"],
        })
        self.default_save_path = prepare_save_path(p["folder"])

    proxy_ok = True

    def stop_all(self, stop):
        (self.sm.session.pause if stop or not self.proxy_ok else self.sm.session.resume)()

    def pieces(self, key):
        handle = self._handles[key]
        status = handle.status()
        if not status.has_metadata:
            return []
        if status.is_seeding:
            return [True] * handle.torrent_file().num_pieces()
        return list(status.pieces)

    def priorities(self, key):
        return list(self._handles[key].get_file_priorities())

    def set_priority(self, key, index, level):
        self._handles[key].file_priority(index, level)
        self.request_save(key)

    def ratio(self, key):
        s = self._handles[key].status()
        return s.all_time_upload / max(s.all_time_download, s.total_wanted, 1)

    def create(self, source, trackers, out):
        """Slow (hashes every byte): call from a background thread."""
        try:
            source = os.path.abspath(source)
            if hasattr(lt, "list_files"):
                torrent = lt.create_torrent(lt.list_files(source))
            else:
                storage = lt.file_storage()
                lt.add_files(storage, source)
                torrent = lt.create_torrent(storage)
            for url in trackers:
                torrent.add_tracker(url)
            torrent.set_creator("Piecewise")
            lt.set_piece_hashes(torrent, os.path.dirname(source))
            with open(out, "wb") as f:
                f.write(lt.bencode(torrent.generate()))
            self.notices.append(f"Created {out}")
        except (OSError, RuntimeError) as exc:
            self.messages.append(f"Couldn't create the torrent: {exc}")

    def network(self, p, password=""):
        self.proxy_ok = False  # torrents stay paused if this fails
        text = p["proxy"].strip()
        url = urlsplit(text)
        kind = {"socks5": 2, "http": 4}.get(url.scheme, 0)  # libtorrent proxy_type_t
        if text and not (kind and url.hostname and url.port):
            raise ValueError("Proxy must look like socks5://host:port or http://host:port")
        if url.password or password is None:
            raise ValueError("Type the proxy password when asked, not in the address. Torrents are paused.")
        policy = 0 if p["require_encryption"] else 1  # 0 = forced, 1 = enabled
        self.sm.session.apply_settings({
            "proxy_type": kind + 1 if url.username else kind,  # password variants
            "proxy_username": url.username or "", "proxy_password": password,
            "proxy_hostname": url.hostname or "", "proxy_port": url.port or 0,
            "out_enc_policy": policy, "in_enc_policy": policy,
        })
        self.proxy_ok = True

    def load_blocklist(self, path):
        rules, count = lt.ip_filter(), 0
        pattern = r"(\d+(?:\.\d+){3})\s*-\s*(\d+(?:\.\d+){3})(?:\s*,\s*(\d+))?"
        v6 = pattern.replace(r"\d+(?:\.\d+){3}", r"[0-9a-fA-F]*:[0-9a-fA-F]*:[0-9a-fA-F:]*")
        if path:
            with open(path, encoding="utf-8", errors="ignore") as f:
                for line in f:
                    found = re.search(pattern, line) or re.search(v6, line)
                    # eMule lists mark allowed ranges with a level above 127.
                    if not found or line.startswith("#") or int(found[3] or 0) > 127:
                        continue
                    try:
                        first, last = (ipaddress.ip_address(ip if ":" in ip else bytes(map(int, ip.split("."))))
                                       for ip in found.group(1, 2))
                    except ValueError:
                        continue
                    if first.version == last.version and first <= last:
                        rules.add_rule(str(first), str(last), 1)
                        count += 1
            self.notices.append(f"IP blocklist loaded: {count} ranges")
        self.sm.session.set_ip_filter(rules)

    def file_path(self, key, index):
        handle = self._handles[key]
        files = handle.torrent_file().files()
        return safe_join(handle.status().save_path, files.file_path(index))

    def stream(self, key):
        self._handles[key].set_flags(lt.torrent_flags.sequential_download)

    order = None  # (sort key, reverse)

    def list_snapshots(self):
        snapshots = super().list_snapshots()
        if self.order:
            snapshots.sort(key=self.order[0], reverse=self.order[1])
        return snapshots

    def preview(self, path):
        info = load_torrent_info(path)
        files = info.files()
        return info.name(), [(files.file_path(i), files.file_size(i)) for i in range(files.num_files())]

    def add_with_options(self, path, folder, wanted, start):
        info = load_torrent_info(path)
        target = prepare_save_path(folder)
        files = info.files()
        check_disk_space(target, sum(files.file_size(i) for i, keep in enumerate(wanted) if keep))
        params = lt.add_torrent_params()
        params.ti, params.save_path = info, target
        params.file_priorities = [4 if keep else 0 for keep in wanted]
        key = str(info.info_hashes().get_best())
        self._add(params, key)
        if not start:
            self.pause(key)

    def idle(self):
        """True when nothing is left to download or move. Queued torrents count as work."""
        def busy(s):
            flags = lt.torrent_flags
            stopped = s.flags & flags.paused and not s.flags & flags.auto_managed
            return s.moving_storage or not (s.is_finished or stopped or s.errc.value())
        return not any(busy(handle.status()) for handle in self._handles.values())

    def ready(self):
        """Magnets that have a file list and are waiting for the user's choice."""
        return [key for key in self.choosing
                if key in self._handles and self._handles[key].status().has_metadata]

    def choose(self, key, folder, wanted, start):
        handle = self._handles[key]
        target = prepare_save_path(folder)
        files = handle.torrent_file().files()
        check_disk_space(target, sum(files.file_size(i) for i, keep in enumerate(wanted) if keep))
        if target != handle.status().save_path:
            handle.move_storage(target, lt.move_flags_t.fail_if_exist)
        handle.prioritize_files([4 if keep else 0 for keep in wanted])
        handle.unset_flags(lt.torrent_flags.upload_mode)
        self.choosing.discard(key)
        (self.resume if start else self.pause)(key)

    def set_trackers(self, key, urls):
        self._handles[key].replace_trackers([{"url": u, "tier": i} for i, u in enumerate(urls)])
        self.request_save(key)

    def add_peer(self, key, host, port):
        self._handles[key].connect_peer((host, port))

    def toggle_super_seeding(self, key):
        handle, flag = self._handles[key], lt.torrent_flags.super_seeding
        (handle.unset_flags if handle.flags() & flag else handle.set_flags)(flag)
        self.request_save(key)

    def totals(self):
        stats = [handle.status() for handle in self._handles.values()]
        return sum(s.all_time_download for s in stats), sum(s.all_time_upload for s in stats)

    def connection_limits(self, connections, slots):
        self.sm.session.apply_settings(
            {"connections_limit": max(connections, 2), "unchoke_slots_limit": slots})

    def block_downloads(self):
        self.sm.session.apply_settings({"download_rate_limit": 1})  # keeps seeding

    def rename_file(self, key, index, name):
        if name in ("", ".", "..") or any(ch in name for ch in "/\\:"):
            raise ValueError("Use a file name, not a path.")
        handle = self._handles[key]
        old = handle.torrent_file().files().file_path(index)
        handle.rename_file(index, os.path.join(os.path.dirname(old), name))
        self.request_save(key)
