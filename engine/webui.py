"""Web remote. The page holds no data; every API call needs the secret token."""
import hmac
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = b"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>Piecewise remote</title>
<style>body{background:#111;color:#eee;font:15px system-ui;margin:16px}input{width:70%}
button{margin:2px;padding:4px 12px;border-radius:12px;border:1px solid #666;background:#222;color:#eee}
li{margin:10px 0}</style>
<h2>Piecewise</h2><input id=m placeholder="Magnet link">
<button onclick="send('add',m.value);m.value=''">Add</button><ul id=l></ul>
<script>
const h={'X-Token':location.hash.slice(1)};
const send=(a,v)=>fetch('api',{method:'POST',headers:h,body:JSON.stringify({a,v})});
async function load(){
 const r=await fetch('api',{headers:h});
 if(!r.ok){l.textContent='This link is missing its token.';return}
 l.replaceChildren(...(await r.json()).map(t=>{
  const i=document.createElement('li');i.textContent=`${t.name}: ${t.state}, ${t.progress}% `;
  for(const [a,label] of [['resume','Start'],['pause','Pause'],['remove','Remove']]){
   const b=document.createElement('button');b.textContent=label;b.onclick=()=>(a!='remove'||confirm('Remove from the list?'))&&send(a,t.key);i.append(b)}
  return i}))}
load();setInterval(load,2000)
</script>"""


class WebUI:
    def __init__(self, token, port, lan):
        # The UI thread replaces `state` and drains `commands`.
        self.state, self.commands = [], []
        web = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 15

            def log_message(self, *args):
                pass

            def reply(self, code, body=b"", kind="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def allowed(self):
                sent = self.headers.get("X-Token", "").encode()
                return self.path == "/api" and hmac.compare_digest(sent, token.encode())

            def do_GET(self):
                if self.path == "/":
                    self.reply(200, PAGE, "text/html; charset=utf-8")
                elif self.allowed():
                    self.reply(200, json.dumps(web.state).encode())
                else:
                    self.reply(403)

            def do_POST(self):
                try:
                    length = int(self.headers.get("Content-Length", 0))
                    if not self.allowed() or not 0 < length <= 10_000:
                        return self.reply(403)
                    data = json.loads(self.rfile.read(length))
                    web.commands.append((str(data["a"]), str(data["v"])))
                except (ValueError, KeyError, TypeError):
                    return self.reply(400)
                self.reply(204)

        self.server = ThreadingHTTPServer(("0.0.0.0" if lan else "127.0.0.1", port), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()
