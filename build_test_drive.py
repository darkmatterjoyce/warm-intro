"""Builds test_drive.html: the real screens with a pretend server, in one file. No installs, no AI."""
import base64, pathlib, re, sys
import segno
root = pathlib.Path(__file__).parent
read = lambda p: (root / p).read_text()
b64 = lambda p: base64.b64encode((root / p).read_bytes()).decode()
script = lambda s: re.findall(r"<script>(.*?)</script>", s, re.S)[-1]
style = lambda s: re.search(r"<style>(.*?)</style>", s, re.S)[1]
phone, board = read("web/phone.html"), read("web/board.html")
pcss = (style(phone).replace(":root{", ":host{").replace("body{margin:0;min-height:100dvh;", ".app{height:100%;overflow-y:auto;overflow-x:hidden;")
        .replace("min-height:100dvh", "min-height:100%").replace("27vw,118px", "106px"))
bcss = style(board).replace("body{margin:0;height:100vh;", ".app{height:720px;width:1280px;").replace("100vh", "720px")
qr = segno.make("WARMUP").svg_data_uri(scale=8, border=2, dark="#15233a", light="#fff")
bjs = re.sub(r"\$\('i'\)\.src='/qr\.svg[^;]*;", lambda m: f"$('i').src={qr!r};", script(board))
assert "/qr.svg" not in bjs and "100dvh" not in pcss
bhtml = re.search(r"(<aside>.*</svg>)<script>", board, re.S)[1]
args = "document,location,history,localStorage,navigator,confirm,fetch,setInterval,addEventListener"
fonts = "".join(f"@font-face{{font-family:{n};src:url(data:font/woff2;base64,{b64('web/static/'+f)}) format('woff2');font-weight:{w}}}"
                for n, f, w in (("Londrina", "londrina.woff2", "900"), ("Patrick", "patrick.woff2", "400"), ("Hanken", "hanken.woff2", "100 900")))
import json
js = (read("web/static/art.js") + f"\nconst PCSS={json.dumps(pcss)},BCSS={json.dumps(bcss)},BHTML={json.dumps(bhtml)};\n"
      f"const PHONE=({args})=>{{{script(phone)}}};\nconst BOARD=({args})=>{{{bjs}}};\n" + read("test_drive/mock.js") + read("test_drive/ui.js"))
js = js.replace("</script", "<\\/script")
(root / "test_drive.html").write_text(read("test_drive/shell.html").replace("/*FONTS*/", fonts).replace("/*JS*/", js))
print("Built test_drive.html")
