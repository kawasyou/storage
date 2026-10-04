"""これを実行するだけ: python run.py
依存ライブラリを入れ、サーバーを起動し、cloudflared があれば公開URLも発行します。"""
import os, sys, shutil, subprocess

here = os.path.dirname(os.path.abspath(__file__))
subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "flask", "waitress"])

env = os.environ.copy()
if "UPLOAD_PASSWORD" not in env:
    env["UPLOAD_PASSWORD"] = input("アップロード用パスワード（空欄＝誰でもアップロード可）: ").strip()
port = env.setdefault("PORT", "8000")

server = subprocess.Popen([sys.executable, os.path.join(here, "public_server.py")], env=env, cwd=here)
try:
    cf = shutil.which("cloudflared")
    if cf:
        print("公開URLは下に表示される https://〜.trycloudflare.com です")
        subprocess.call([cf, "tunnel", "--url", f"http://localhost:{port}"])
    else:
        print("cloudflared が未インストールのため、このPC内(http://localhost:%s)だけで動いています。" % port)
        print("公開するには:  winget install Cloudflare.cloudflared  (Mac: brew install cloudflared)")
        server.wait()
except KeyboardInterrupt:
    pass
finally:
    server.terminate()
