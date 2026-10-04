"""誰でも使えるファイル置き場（容量＝このPCのディスク）。
設定は環境変数:
  UPLOAD_PASSWORD  設定するとアップロード時に必要（空=誰でもOK）。ダウンロードはリンクを知っていれば誰でも可
  MIN_FREE_GB      ディスク空きがこれ未満になったら受付停止（既定5）
  MAX_FILE_GB      1ファイルの上限（0=無制限）
  EXPIRE_DAYS      この日数で自動削除（0=無期限）
"""
import os, re, time, shutil, hmac, secrets, threading
from flask import Flask, request, jsonify, Response, abort, send_from_directory
from werkzeug.exceptions import HTTPException

E = os.environ.get
UPW = E("UPLOAD_PASSWORD", "")
STORAGE = os.path.abspath(E("STORAGE_DIR", "storage"))
MIN_FREE = float(E("MIN_FREE_GB", "5")) * 1e9
MAX_FILE = float(E("MAX_FILE_GB", "0")) * 1e9
EXPIRE = float(E("EXPIRE_DAYS", "0")) * 86400
PORT = int(E("PORT", "8000"))
os.makedirs(STORAGE, exist_ok=True)
app = Flask(__name__)
ID = re.compile(r"^[A-Za-z0-9_-]{6,16}$")


@app.errorhandler(HTTPException)
def on_err(e):
    return jsonify(error=e.description), e.code


def safe(name):
    name = os.path.basename((name or "").replace("\\", "/")).strip()
    if not name or name.startswith(".") or name.endswith(".part"):
        abort(400, "不正なファイル名です")
    return name


def owner(id, key):
    p = os.path.join(STORAGE, id, ".key")
    return ID.match(id) and os.path.isfile(p) and hmac.compare_digest(open(p).read(), key)


@app.get("/")
def index():
    return Response(PAGE, mimetype="text/html")


@app.get("/api/config")
def config():
    return jsonify(pw=bool(UPW), expire_days=EXPIRE / 86400, max_gb=MAX_FILE / 1e9)


@app.post("/api/upload")
def upload():
    """チャンク追記方式（Cloudflare経由の100MB制限対策）"""
    if UPW and not hmac.compare_digest(request.headers.get("X-Password", ""), UPW):
        abort(401, "パスワードが違います")
    name = safe(request.args.get("name"))
    offset = int(request.args.get("offset", 0))
    if offset == 0:
        if shutil.disk_usage(STORAGE).free < MIN_FREE:
            abort(507, "サーバーの空き容量が少ないため受け付けできません")
        id, key = secrets.token_urlsafe(6), secrets.token_urlsafe(12)
        os.makedirs(os.path.join(STORAGE, id))
        with open(os.path.join(STORAGE, id, ".key"), "w") as f:
            f.write(key)
        mode = "wb"
    else:
        id, key = request.args.get("id", ""), request.args.get("key", "")
        if not owner(id, key):
            abort(403, "不正なリクエストです")
        mode = "ab"
    d = os.path.join(STORAGE, id)
    part = os.path.join(d, name + ".part")
    if mode == "ab" and (not os.path.exists(part) or os.path.getsize(part) != offset):
        abort(409, "位置が一致しません。最初からやり直してください")
    total = offset
    with open(part, mode) as f:
        while True:
            buf = request.stream.read(1 << 20)
            if not buf:
                break
            total += len(buf)
            if MAX_FILE and total > MAX_FILE:
                f.close()
                shutil.rmtree(d, ignore_errors=True)
                abort(413, "ファイルサイズの上限を超えています")
            f.write(buf)
    if request.args.get("done") == "1":
        os.replace(part, os.path.join(d, name))
    return jsonify(id=id, key=key, url=f"/d/{id}/{name}")


@app.get("/d/<id>/<name>")
def download(id, name):
    if not ID.match(id):
        abort(404)
    # 常に「ダウンロード」として返す（アップロードされたHTMLがこのサイト上で動くのを防ぐ）
    return send_from_directory(os.path.join(STORAGE, id), safe(name), as_attachment=True)


@app.delete("/api/delete")
def delete():
    id, key = request.args.get("id", ""), request.args.get("key", "")
    if not owner(id, key):
        abort(403, "削除できません")
    shutil.rmtree(os.path.join(STORAGE, id), ignore_errors=True)
    return jsonify(ok=True)


def sweep():
    while True:
        if EXPIRE:
            for d in os.scandir(STORAGE):
                if d.is_dir() and time.time() - d.stat().st_mtime > EXPIRE:
                    shutil.rmtree(d.path, ignore_errors=True)
        time.sleep(3600)


PAGE = """<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>ファイル置き場</title>
<style>
:root{--bg:#f3f6f8;--card:#fff;--ink:#16222b;--sub:#5b6b77;--line:#d5dde3;--ac:#0b6e8a;--dg:#b3261e}
@media(prefers-color-scheme:dark){:root{--bg:#10181e;--card:#17222a;--ink:#e6edf1;--sub:#8fa1ad;--line:#2a3a45;--ac:#3fb4d4;--dg:#ff8a80}}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 "Hiragino Sans","Yu Gothic UI","Noto Sans JP",system-ui,sans-serif}
main{max-width:720px;margin:0 auto;padding:28px 16px}
section{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:16px;margin-bottom:16px}
h1{font-size:22px;margin:0 0 16px}h2{font-size:15px;margin:0 0 10px}
input{width:100%;box-sizing:border-box;padding:8px;margin-bottom:10px;border:1px solid var(--line);border-radius:6px;background:var(--bg);color:var(--ink);font:inherit}
button{font:inherit;padding:6px 12px;border-radius:6px;border:1px solid var(--line);background:var(--card);color:var(--ink);cursor:pointer}
button.d{color:var(--dg)}
#drop{border:2px dashed var(--line);border-radius:8px;padding:26px;text-align:center;color:var(--sub);cursor:pointer}
#drop.o{border-color:var(--ac)}progress{width:100%;margin-top:10px;display:none}
ul{list-style:none;margin:0;padding:0}li{display:flex;gap:8px;align-items:center;padding:8px 0;border-top:1px solid var(--line)}li:first-child{border:0}
.n{flex:1;overflow-wrap:anywhere}.s{color:var(--sub);font-size:13px}#m{min-height:1.5em;font-size:14px;color:var(--sub)}
</style></head><body><main>
<h1>ファイル置き場</h1>
<section><h2>アップロード</h2>
<input id="pw" type="password" placeholder="アップロード用パスワード" hidden>
<div id="drop" tabindex="0">ここにドロップ、またはクリックして選択</div>
<input id="f" type="file" multiple hidden><progress id="p" max="100"></progress><div id="m"></div></section>
<section><h2>このブラウザでアップロードしたファイル</h2><ul id="l"></ul>
<p class="s" id="note"></p></section>
</main><script>
const $=i=>document.getElementById(i),CH=40*1024*1024,KEY="mine";
const fmt=n=>n<1048576?(n/1024).toFixed(1)+" KB":n<1073741824?(n/1048576).toFixed(1)+" MB":(n/1073741824).toFixed(2)+" GB";
const say=t=>$("m").textContent=t,q=o=>new URLSearchParams(o).toString();
const mine=()=>{try{return JSON.parse(localStorage.getItem(KEY)||"[]")}catch{return[]}};
const save=a=>{try{localStorage.setItem(KEY,JSON.stringify(a))}catch{}};
function render(){
  const ul=$("l");ul.textContent="";const a=mine();
  if(!a.length){ul.textContent="まだありません";return}
  a.forEach(f=>{
    const li=document.createElement("li"),n=document.createElement("span"),s=document.createElement("span"),
    c=document.createElement("button"),x=document.createElement("button");
    n.className="n";n.textContent=f.name;s.className="s";s.textContent=fmt(f.size);
    c.textContent="リンクをコピー";c.onclick=async()=>{await navigator.clipboard.writeText(location.origin+f.url);say("コピーしました")};
    x.textContent="削除";x.className="d";
    x.onclick=async()=>{if(!confirm(f.name+" を削除しますか？"))return;
      await fetch("/api/delete?"+q({id:f.id,key:f.key}),{method:"DELETE"});save(mine().filter(y=>y.id!==f.id));render()};
    li.append(n,s,c,x);ul.append(li);
  });
}
function send(name,blob,o,onp){return new Promise((ok,ng)=>{
  const x=new XMLHttpRequest();x.open("POST","/api/upload?"+q({name,...o}));
  if($("pw").value)x.setRequestHeader("X-Password",$("pw").value);
  x.upload.onprogress=e=>onp(e.loaded);
  x.onload=()=>{let j={};try{j=JSON.parse(x.responseText)}catch{}x.status==200?ok(j):ng(new Error(j.error||x.status))};
  x.onerror=()=>ng(new Error("通信エラー"));x.send(blob)})}
async function up(files){
  const p=$("p");p.style.display="block";
  for(const file of files){
    try{
      let off=0,id="",key="",r;
      do{
        const end=Math.min(off+CH,file.size),base=off;
        r=await send(file.name,file.slice(off,end),{offset:off,done:end>=file.size?1:0,id,key},l=>{
          p.value=(base+l)/Math.max(file.size,1)*100;say(file.name+" "+fmt(base+l)+" / "+fmt(file.size))});
        id=r.id;key=r.key;off=end;
      }while(off<file.size);
      save([{id,key,name:file.name,size:file.size,url:r.url.split("/").map((s,i)=>i<3?s:encodeURIComponent(s)).join("/")},...mine()]);
      say(file.name+" を保存しました");
    }catch(e){say(file.name+" の失敗: "+e.message);break}
  }
  p.style.display="none";render();
}
fetch("/api/config").then(r=>r.json()).then(c=>{
  $("pw").hidden=!c.pw;
  $("note").textContent="リンクを知っている人は誰でもダウンロードできます。"+(c.expire_days?c.expire_days+"日で自動削除されます。":"")+(c.max_gb?"1ファイル"+c.max_gb+"GBまで。":"");
});
const dr=$("drop"),fi=$("f");
dr.onclick=()=>fi.click();fi.onchange=()=>{up([...fi.files]);fi.value=""};
dr.ondragover=e=>{e.preventDefault();dr.classList.add("o")};dr.ondragleave=()=>dr.classList.remove("o");
dr.ondrop=e=>{e.preventDefault();dr.classList.remove("o");up([...e.dataTransfer.files])};
render();
</script></body></html>"""

if __name__ == "__main__":
    from waitress import serve
    threading.Thread(target=sweep, daemon=True).start()
    print(f"起動: http://localhost:{PORT}  保存先: {STORAGE}")
    serve(app, host="0.0.0.0", port=PORT, max_request_body_size=1 << 40)
