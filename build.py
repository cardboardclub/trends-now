"""Embed the subset Montserrat font into site/interest.html (fonts/montserrat-sub.woff2)."""
import base64
font = base64.b64encode(open("fonts/montserrat-sub.woff2", "rb").read()).decode()
open("site/interest.html", "w").write(open("interest.src.html").read().replace("__FONT__", font))
