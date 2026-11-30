"""Embed the subset Montserrat font (fonts/montserrat-sub.woff2) into each widget page."""
import base64
import glob
import os

font = base64.b64encode(open("fonts/montserrat-sub.woff2", "rb").read()).decode()
for src in glob.glob("*.src.html"):
    out = os.path.join("site", src.replace(".src.html", ".html"))
    open(out, "w").write(open(src).read().replace("__FONT__", font))
    print("built", out)
