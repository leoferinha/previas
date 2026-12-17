"""Gera as prévias (site + links + posts) e a página do lote a partir de lote.json.
Uso: python3 gerar_lote.py lote.json saida/
"""
import json, re, sys, os, base64, asyncio, html, urllib.parse
from pathlib import Path

AQUI = Path(__file__).parent
SITE = (AQUI / "site-oficina.html").read_text()
LINKS = (AQUI / "links-oficina.html").read_text()
POSTS = (AQUI / "posts-oficina.html").read_text()
FONTES = os.environ.get("FONTES_CSS")  # opcional, só pra renderizar com a fonte certa offline

def troca_config(tpl, cfg):
    i = tpl.index("const CONFIG = {")
    j = tpl.index("};", i) + 2
    return tpl[:i] + "const CONFIG = " + json.dumps(cfg, ensure_ascii=False, indent=2) + ";" + tpl[j:]

import re as _re, unicodedata as _ud
def icone_de(t):
    x = _ud.normalize("NFD", t.lower()); x = "".join(c for c in x if not _ud.combining(c))
    for pat, k in [("oleo|filtro", "oleo"), ("freio|pastilha", "freio"), ("suspens|amortec", "suspensao"), ("eletr|bateria|pane", "eletrica"),
                   ("pneu|alinh|balanc", "pneu"), ("revis|preventiv", "revisao"), ("injec|scanner|diagn", "scanner"), ("solda", "solda"),
                   ("reboque|guincho|socorro", "guincho"), ("caminh|pesad|diesel|utilit", "caminhao"), ("embreag", "embreagem"), ("moto", "moto"),
                   ("agric|trator|maquin|florest", "trator"), ("motor|arrefec", "motor")]:
        if _re.search(pat, x): return k
    return "chave"

PACOTES = {
  "oficina": {
    "mito": {"afirmacao": "Carro novo não precisa de revisão.", "resposta": "Mito", "texto": "As revisões mantêm a garantia e pegam desgastes no começo, quando o conserto é mais barato."},
    "extra": {"selo": "Dica do mecânico", "icone": "scanner", "titulo": "Luz da injeção acesa: e agora?", "texto": "Não ignore. Pode ser um sensor simples ou algo que vira prejuízo se esperar. Um diagnóstico com scanner mostra o que é.", "cta": "Agende o diagnóstico"},
  },
  "diesel": {
    "mito": {"afirmacao": "Diesel parado no tanque não estraga.", "resposta": "Mito", "texto": "Com o tempo o diesel acumula água e borra, que entopem filtros e bicos. Drenar e trocar filtros evita dor de cabeça."},
    "extra": {"selo": "Dica do mecânico", "icone": "solda", "titulo": "Trinca no chassi não espera", "texto": "Trinca em chassi, implemento ou tanque precisa de solda com o processo certo. Traga pra avaliar antes que vire quebra no meio do serviço.", "cta": "Mande uma foto no WhatsApp"},
  },
  "moto": {
    "mito": {"afirmacao": "Corrente de moto não precisa de lubrificação.", "resposta": "Mito", "texto": "Corrente seca gasta coroa e pinhão muito mais rápido. Limpar e lubrificar a cada 500 km sai bem mais barato que trocar a relação."},
    "extra": {"selo": "Dica do mecânico", "icone": "moto", "titulo": "Freio da moto chiando?", "texto": "Pode ser pastilha no fim ou disco empenado. Não espere: freio de moto é a sua segurança.", "cta": "Agende a revisão"},
  },
  "pneu": {
    "mito": {"afirmacao": "Pneu careca só faz diferença na chuva.", "resposta": "Mito", "texto": "Pneu gasto aumenta a distância de frenagem também no seco e esquenta mais. O limite legal é 1,6 mm de sulco."},
    "extra": {"selo": "Dica rápida", "icone": "pneu", "titulo": "Calibre os pneus a cada 15 dias", "texto": "Pneu murcho gasta mais combustível e desgasta as laterais. Calibre sempre com o pneu frio.", "cta": "Passe aqui pra calibrar"},
  },
  "guincho": {
    "mito": {"afirmacao": "Dá pra rebocar qualquer carro com corda.", "resposta": "Mito", "texto": "Carros automáticos e com tração integral podem danificar o câmbio se rebocados do jeito errado. O seguro é a plataforma."},
    "extra": {"selo": "Dica rápida", "icone": "eletrica", "titulo": "Bateria arriou?", "texto": "Nem sempre precisa de guincho: às vezes uma carga resolve. Mande a sua localização e a gente orienta pelo WhatsApp.", "cta": "Chame no WhatsApp"},
  },
}

def hr(t):
    h, m = t.split(":"); return f"{int(h)}h" + ("" if m == "00" else m)

def horario_txt(h):
    dias = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]
    if all(h.get(d) == ["00:00", "24:00"] for d in dias):
        return "Socorro 24 horas, todos os dias"
    s = h.get("seg")
    if not s: return "Chame no WhatsApp"
    t = f"Segunda a sexta, {hr(s[0])} às {hr(s[-1])}"
    if h.get("sab"): t += f". Sábado até {hr(h['sab'][-1])}"
    return t

async def gera_posts(oficinas, saida):
    from playwright.async_api import async_playwright
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path="/usr/bin/google-chrome")
        pg = await b.new_page()
        if FONTES:
            css = Path(FONTES).read_text()
            await pg.route("https://fonts.googleapis.com/**", lambda r: r.fulfill(status=200, content_type="text/css", body=css))
        tmp = saida / "_posts.html"; tmp.write_text(POSTS)
        await pg.goto(tmp.as_uri()); await pg.wait_for_timeout(1200); await pg.evaluate("window.ICONES_OK")
        for o in oficinas:
            pasta = saida / o["slug"] / "posts"; pasta.mkdir(parents=True, exist_ok=True)
            marca = {"nome": o["nome"], "zap": o["telefone"], "insta": o.get("instagram", ""), "cor": o["cor"]}
            await pg.evaluate("""async (src) => { if (!src) { logoImg = null; return; } const im = new Image(); im.src = src; await im.decode(); logoImg = im; }""",
                              ("data:image/png;base64," + base64.b64encode(Path(o["logoArquivo"]).read_bytes()).decode()) if o.get("logoArquivo") else "")
            aviso = ("aviso", {"selo": "Horário de atendimento", "titulo": o.get("avisoTitulo") or horario_txt(o["horarios"]),
                     "texto": o.get("avisoTexto", "Chame no WhatsApp e receba seu orçamento sem compromisso.")})
            pac = PACOTES.get(o.get("nicho", "oficina"), PACOTES["oficina"])
            base = o.get("posts", {})
            s0 = o["servicos"][0]
            svc = ("servico", {"icone": icone_de(s0["titulo"]), "servico": s0["titulo"], "texto": s0["texto"], "cta": "Peça seu orçamento"})
            feed = [("dica", base.get("dica", {})), svc, ("lista", base.get("lista", {})), ("mito", pac["mito"]), aviso, ("dica", pac["extra"])]
            stories = [svc, aviso, ("mito", pac["mito"])]
            (pasta.parent / "stories").mkdir(exist_ok=True)
            for fmt, lista, dest in (("feed", feed, pasta), ("story", stories, pasta.parent / "stories")):
                for n, (k, ex) in enumerate(lista, 1):
                    d = await pg.evaluate("""([m, k, extra, fmt]) => { Object.assign(MARCA, m); window._def = window._def || JSON.parse(JSON.stringify(dados));
                        dados[k] = Object.assign({}, window._def[k], extra); formato = fmt; cv.height = fmt === "feed" ? 1350 : 1920;
                        previa = true; render(k); return cv.toDataURL('image/jpeg', .88); }""", [marca, k, ex, fmt])
                    (dest / f"{n}.jpg").write_bytes(base64.b64decode(d.split(",")[1]))
        tmp.unlink(); await b.close()

def main():
    lote = json.loads(Path(sys.argv[1]).read_text())
    saida = Path(sys.argv[2]); saida.mkdir(parents=True, exist_ok=True)
    base = lote["base"].rstrip("/")
    for o in lote["oficinas"]:
        pasta = saida / o["slug"]; (pasta / "links").mkdir(parents=True, exist_ok=True)
        import shutil
        for k in ("logo", "fotoCapa"):
            if o.get(k + "Arquivo"): shutil.copy(o[k + "Arquivo"], pasta / o[k])
        url = f"{base}/{o['slug']}/"
        cfg = {
            "previa": True, "nome": o["nome"], "titulo": o["titulo"], "slogan": o["slogan"], "cidade": lote["cidade"],
            "cor": o["cor"], "logo": o.get("logo", ""), "fotoCapa": o.get("fotoCapa", ""),
            "whatsapp": o["whatsapp"], "telefone": o["telefone"], "endereco": o["endereco"], "mapa": o["endereco"],
            "instagram": o.get("instagram", ""), "desde": o.get("desde"), "nota": o.get("nota"), "avaliacoes": o.get("avaliacoes"),
            "linkAvaliar": "", "mensagemWhats": "Olá! Vi o site de vocês e gostaria de um orçamento.",
            "animacao": o.get("animacao", "oleo"), "horarios": o["horarios"], "servicos": o["servicos"],
            "diferenciais": o["diferenciais"], "siteHoje": o.get("siteHoje", "Sem site"), "hojeExtra": o.get("hojeExtra", []), "categoria": o.get("categoria", "Oficina mecânica"),
            "postsPrevia": [f"posts/{i}.jpg" for i in range(1, 7)], "storiesPrevia": [f"stories/{i}.jpg" for i in range(1, 4)],
            "animacaoTitulo": o.get("animacaoTitulo", "Troca de óleo e filtros"), "animacaoTexto": o.get("animacaoTexto", "Agende pelo WhatsApp"), "fotos": [],
            "depoimentos": o.get("depoimentos", []), "faq": o.get("faq", []),
            "creditos": {"texto": "Site por Leonardo Plinta", "url": "https://www.linkedin.com/in/leoplinta/"},
        }
        (pasta / "index.html").write_text(troca_config(SITE, cfg))
        lcfg = {
            "previa": True, "nome": o["nome"], "descricao": o["bio"].replace("\n", " "), "cidade": lote["cidade"], "cor": o["cor"],
            "logo": ("../" + o["logo"]) if o.get("logo") else "", "capa": ("../" + o["fotoCapa"]) if o.get("fotoCapa") else "",
            "whatsapp": o["whatsapp"], "telefone": o["telefone"], "endereco": o["endereco"], "site": url,
            "instagram": o.get("instagram", ""), "linkAvaliar": "", "nota": o.get("nota"), "avaliacoes": o.get("avaliacoes"),
            "mensagemWhats": "Olá! Vim pelo Instagram e gostaria de um orçamento.", "destaque": None,
            "servicos": [s["titulo"] for s in o["servicos"]], "horarios": o["horarios"], "links": [],
            "creditos": {"texto": "Leonardo Plinta", "url": "https://www.linkedin.com/in/leoplinta/"},
        }
        (pasta / "links" / "index.html").write_text(troca_config(LINKS, lcfg))
        o["_url"] = url
        o["_msg"] = o["mensagem"].replace("{link}", url)
    asyncio.run(gera_posts(lote["oficinas"], saida))

    cards = []
    for i, o in enumerate(lote["oficinas"], 1):
        wa = f"https://wa.me/{o['whatsapp']}?text={urllib.parse.quote(o['_msg'])}"
        cards.append(f"""<article data-id="{o['slug']}">
  <div class="topo"><span class="n">{i:02d}</span><div><h2>{html.escape(o['nome'])}</h2><p class="end">{html.escape(o['endereco'])} · {html.escape(o['telefone'])}</p></div>
  <label class="ok"><input type="checkbox"> enviado</label></div>
  <p class="prob"><b>O que encontrei:</b> {html.escape(o['problema'])}</p>
  {f'<p class="conf"><b>Conferir antes:</b> {html.escape(o["conferir"])}</p>' if o.get('conferir') else ''}
  <details><summary>Ver mensagem</summary><pre>{html.escape(o['_msg'])}</pre></details>
  <div class="acoes"><a class="b1" href="{html.escape(wa)}" target="_blank" rel="noopener">Abrir no WhatsApp</a><a class="b2" href="{o['_url']}" target="_blank" rel="noopener">Ver prévia</a><a class="b2" href="{o['_url']}links/" target="_blank" rel="noopener">Ver links</a></div>
</article>""")
    lote_html = f"""<!DOCTYPE html><html lang="pt-BR"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>Lote · {html.escape(lote['cidade'])} · {lote['data']}</title>
<link href="https://fonts.googleapis.com/css2?family=Archivo:wght@400;500;600;700&display=swap" rel="stylesheet">
<style>*{{box-sizing:border-box;margin:0;padding:0}}body{{font-family:Archivo,system-ui,sans-serif;background:#F3F0EA;color:#151412;padding:28px 18px 60px}}
main{{max-width:720px;margin:0 auto}}h1{{font-size:1.8rem;letter-spacing:-.03em}}.sub{{color:#76726A;margin:6px 0 26px}}
article{{background:#fff;border:1px solid #D9D4CA;border-radius:8px;padding:20px;margin-bottom:14px;transition:opacity .3s}}article.feito{{opacity:.45}}
.topo{{display:flex;gap:14px;align-items:flex-start}}.topo>div{{flex:1}}.n{{color:#76726A;font-size:.85rem;padding-top:4px}}h2{{font-size:1.2rem;letter-spacing:-.02em}}
.end{{color:#76726A;font-size:.86rem;margin-top:2px}}.ok{{font-size:.85rem;color:#76726A;display:flex;gap:6px;align-items:center;white-space:nowrap}}
.prob,.conf{{font-size:.95rem;margin-top:14px;line-height:1.5}}.conf{{color:#9A4A12}}details{{margin-top:12px}}summary{{cursor:pointer;font-size:.9rem;color:#3A3833}}
pre{{white-space:pre-wrap;font-family:inherit;font-size:.92rem;background:#F3F0EA;border-radius:6px;padding:14px;margin-top:8px;line-height:1.5}}
.acoes{{display:flex;flex-wrap:wrap;gap:8px;margin-top:16px}}.acoes a{{padding:11px 16px;border-radius:6px;font-weight:600;font-size:.9rem;text-decoration:none}}
.b1{{background:#151412;color:#F3F0EA}}.b2{{border:1px solid #D9D4CA;color:#151412}}</style></head><body><main>
<h1>Lote de {html.escape(lote['cidade'])}</h1><p class="sub">{lote['data']} · {len(lote['oficinas'])} oficinas · toque em "Abrir no WhatsApp", confira e envie.</p>
{''.join(cards)}
</main><script>
document.querySelectorAll("article").forEach(a => {{ const id = "lote:" + a.dataset.id, c = a.querySelector("input");
  try {{ c.checked = localStorage.getItem(id) === "1"; }} catch (e) {{}} a.classList.toggle("feito", c.checked);
  c.onchange = () => {{ a.classList.toggle("feito", c.checked); try {{ localStorage.setItem(id, c.checked ? "1" : "0"); }} catch (e) {{}} }}; }});
</script></body></html>"""
    (saida / lote.get("arquivo", "lote.html")).write_text(lote_html)
    print("ok:", [o["slug"] for o in lote["oficinas"]])

if __name__ == "__main__":
    main()
