import urllib.error, notion_ticket as nt
def t(name, m, p, b=None, show=lambda r: "ok"):
    try: print(name, show(nt.notion(m, p, b)))
    except (nt.Problem, urllib.error.HTTPError) as e: print(name, "FAILED", getattr(e, "code", e))
t("user", "GET", "users/me", show=lambda r: r["type"])
t("tickets database", "GET", "databases/b22f71a3697446f8990bdda208f666c2", show=lambda r: [d["id"] for d in r["data_sources"]])
t("tickets data source", "GET", "data_sources/" + nt.TICKETS)
t("AW-194 page", "GET", "pages/445f662020b181d58d9be1fe1b2d6e5f")
for kind in ("page", "data_source"):
    t("visible " + kind, "POST", "search", {"filter": {"property": "object", "value": kind}}, lambda r: (len(r["results"]), "more" if r["has_more"] else "all"))
