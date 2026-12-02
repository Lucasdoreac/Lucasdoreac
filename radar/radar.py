#!/usr/bin/env python3
"""Radar de atributos do Lucas: classifica todos os repositórios públicos em áreas e desenha o polígono.

Roda todo dia pelo workflow .github/workflows/radar.yml, então todo repositório novo entra sozinho. Sem
dependências: só a biblioteca padrão. Lê radar/radar.toml (áreas, palavras-chave, ajustes manuais) e escreve
dist/radar-light.svg, dist/radar-dark.svg e RADAR.md.

Pontuação de um repositório: 1, mais até 2 pelo tamanho (escala logarítmica), mais 1 se teve trabalho nos
últimos 90 dias. Repositório próprio soma em "construído"; fork soma metade em "estudando". O nível de cada área
vai de 0 a 100 e cresce cada vez mais devagar (100 * (1 - e^(-pontos/30))): subir de 90 custa mais que de 10.
"""

from __future__ import annotations

import json
import math
import os
import sys
import tomllib
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
CONFIG = RAIZ / "radar" / "radar.toml"


def baixar_repos(usuario: str) -> list[dict]:
    repos, pagina = [], 1
    token = os.environ.get("GITHUB_TOKEN")
    while True:
        req = urllib.request.Request(f"https://api.github.com/users/{usuario}/repos?per_page=100&page={pagina}&type=owner",
                                     headers={"Accept": "application/vnd.github+json", "User-Agent": "radar-atributos",
                                              **({"Authorization": f"Bearer {token}"} if token else {})})
        with urllib.request.urlopen(req, timeout=30) as resp:
            lote = json.load(resp)
        if not lote:
            return repos
        repos += lote
        pagina += 1


import re as _re

_PALAVRA = _re.compile(r"[a-z0-9à-ú]+")


def areas_do_repo(repo: dict, areas: list[dict], ajustes: dict) -> list[str]:
    """Casa palavra inteira (ou começo de palavra), não pedaço: "ui" não casa dentro de "guia"."""
    if repo["name"] in ajustes:
        return list(ajustes[repo["name"]])
    texto = " ".join([repo["name"].replace("-", " ").replace("_", " "), repo.get("description") or "",
                      " ".join(repo.get("topics") or [])]).lower()
    palavras = _PALAVRA.findall(texto)
    def casa(chave: str) -> bool:
        return (" " in chave and chave in texto) or any(p.startswith(chave) for p in palavras)
    achadas = [a["nome"] for a in areas if any(casa(c) for c in a["chaves"])]
    lingua = LINGUAGEM.get(repo.get("language") or "")
    if not achadas and lingua:
        achadas = [lingua]  # sem pista no texto, a linguagem decide uma área só
    return achadas


LINGUAGEM = {"Python": "Engenharia de software", "Go": "Engenharia de software", "Swift": "Engenharia de software",
             "Java": "Engenharia de software", "Ruby": "Engenharia de software", "PHP": "Produto e negócio",
             "HTML": "Frontend e acessibilidade", "CSS": "Frontend e acessibilidade", "JavaScript": "Frontend e acessibilidade",
             "TypeScript": "Frontend e acessibilidade", "Shell": "Infraestrutura e DevOps", "C#": "Computação gráfica e jogos",
             "GLSL": "Computação gráfica e jogos", "Rust": "Engenharia de software", "Jupyter Notebook": "Dados, PLN e IA clássica"}


def pontos(repo: dict, agora: datetime) -> float:
    tamanho = min(math.log2((repo.get("size") or 0) + 1) / 5, 2)
    atualizado = datetime.fromisoformat(repo["pushed_at"].replace("Z", "+00:00")) if repo.get("pushed_at") else None
    recente = 1 if atualizado and (agora - atualizado).days <= 90 else 0
    return 1 + tamanho + recente


def nivel(p: float) -> int:
    return round(100 * (1 - math.exp(-p / 30)))


def calcular(repos: list[dict], cfg: dict, agora: datetime) -> list[dict]:
    areas = cfg["area"]
    resultado = {a["nome"]: {"nome": a["nome"], "proximo": a["proximo"], "construido": 0.0, "estudando": 0.0,
                             "repos": [], "forks": []} for a in areas}
    for repo in repos:
        if repo.get("archived") or repo.get("private"):
            continue
        for nome in areas_do_repo(repo, areas, cfg.get("ajustes", {})):
            alvo = resultado[nome]
            if repo.get("fork"):
                alvo["estudando"] += pontos(repo, agora) / 2
                alvo["forks"].append(repo)
            else:
                alvo["construido"] += pontos(repo, agora)
                alvo["repos"].append(repo)
    for a in resultado.values():
        a["nivel"] = nivel(a["construido"])
        a["nivel_estudo"] = nivel(a["construido"] + a["estudando"])
    return list(resultado.values())


def svg(areas: list[dict], tema: dict) -> str:
    n, cx, cy, r = len(areas), 450, 300, 200
    def ponto(i: int, frac: float) -> tuple[float, float]:
        ang = -math.pi / 2 + 2 * math.pi * i / n
        return cx + r * frac * math.cos(ang), cy + r * frac * math.sin(ang)
    def poligono(fracs: list[float]) -> str:
        return " ".join(f"{x:.1f},{y:.1f}" for x, y in (ponto(i, f) for i, f in enumerate(fracs)))
    partes = [f'<svg xmlns="http://www.w3.org/2000/svg" width="900" height="600" viewBox="0 0 900 600" role="img" '
              f'aria-label="Radar de atributos com {n} áreas; o polígono cheio é o que já construí, o tracejado inclui o que estudo.">',
              f'<rect width="900" height="600" rx="12" fill="{tema["fundo"]}"/>']
    for anel in (0.25, 0.5, 0.75, 1.0):
        partes.append(f'<polygon points="{poligono([anel] * n)}" fill="none" stroke="{tema["grade"]}" stroke-width="1"/>')
    for i in range(n):
        x, y = ponto(i, 1)
        partes.append(f'<line x1="{cx}" y1="{cy}" x2="{x:.1f}" y2="{y:.1f}" stroke="{tema["grade"]}" stroke-width="1"/>')
    partes.append(f'<polygon points="{poligono([max(a["nivel_estudo"], 3) / 100 for a in areas])}" fill="none" '
                  f'stroke="{tema["estudo"]}" stroke-width="2" stroke-dasharray="6 5"/>')
    partes.append(f'<polygon points="{poligono([max(a["nivel"], 3) / 100 for a in areas])}" fill="{tema["cheio"]}" '
                  f'fill-opacity="0.35" stroke="{tema["cheio"]}" stroke-width="2.5"/>')
    for i, a in enumerate(areas):
        x, y = ponto(i, 1.18)
        ancora = "middle" if abs(x - cx) < 30 else ("start" if x > cx else "end")
        partes.append(f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{ancora}" font-family="system-ui, sans-serif" '
                      f'font-size="13" font-weight="600" fill="{tema["texto"]}">{a["nome"]}</text>')
        partes.append(f'<text x="{x:.1f}" y="{y + 16:.1f}" text-anchor="{ancora}" font-family="system-ui, sans-serif" '
                      f'font-size="12" fill="{tema["suave"]}">nível {a["nivel"]}</text>')
    partes.append(f'<text x="24" y="580" font-family="system-ui, sans-serif" font-size="12" fill="{tema["suave"]}">'
                  f'Cheio: construído · Tracejado: com o que estudo (forks) · gerado {datetime.now(timezone.utc).date()}</text>')
    partes.append("</svg>")
    return "\n".join(partes) + "\n"


TEMAS = {
    "light": {"fundo": "#f6f8fa", "grade": "#d0d7de", "cheio": "#0969da", "estudo": "#bf8700", "texto": "#1f2328", "suave": "#57606a"},
    "dark": {"fundo": "#0d1117", "grade": "#30363d", "cheio": "#58a6ff", "estudo": "#e3b341", "texto": "#e6edf3", "suave": "#8b949e"},
}


def relatorio(areas: list[dict], repos: list[dict]) -> str:
    ordem = sorted(areas, key=lambda a: a["nivel"])
    linhas = ["# Radar de atributos", "",
              "Gerado todo dia a partir de todos os repositórios públicos. Cada repositório novo entra sozinho.",
              "O trabalho em repositórios privados (SOBER e harness de desenvolvimento) não entra na conta; por isso",
              "agentes, verificação e infraestrutura aparecem abaixo do que de fato pratico.", "",
              "<picture>", '  <source media="(prefers-color-scheme: dark)" srcset="dist/radar-dark.svg">',
              '  <img alt="Radar de atributos por área" src="dist/radar-light.svg">', "</picture>", "",
              "## Onde subir primeiro (do nível mais baixo ao mais alto)", "",
              "| Área | Nível | Com estudo | Construídos | Estudando | Próximo projeto que sobe esta área |",
              "|---|---:|---:|---:|---:|---|"]
    for a in ordem:
        linhas.append(f"| {a['nome']} | {a['nivel']} | {a['nivel_estudo']} | {len(a['repos'])} | {len(a['forks'])} | {a['proximo']} |")
    linhas += ["", "## Repositórios por área", ""]
    for a in sorted(areas, key=lambda a: -a["nivel"]):
        linhas.append(f"### {a['nome']} (nível {a['nivel']})")
        for r in sorted(a["repos"], key=lambda r: r.get("pushed_at") or "", reverse=True):
            site = f" · [site]({r['homepage']})" if r.get("homepage") else ""
            linhas.append(f"- [{r['name']}]({r['html_url']}){site}")
        if a["forks"]:
            linhas.append("- Estudando: " + ", ".join(f"[{r['name']}]({r['html_url']})" for r in a["forks"]))
        linhas.append("")
    proprios = [r for r in repos if not r.get("fork") and not r.get("private") and not r.get("archived")]
    sem_area = [r["name"] for r in proprios if not any(r in a["repos"] for a in areas)]
    candidatos = [r for r in proprios if not r.get("homepage") and (r.get("language") or "") in ("HTML", "JavaScript", "TypeScript", "CSS")]
    linhas += ["## Candidatos a página publicada (tem front e ainda não tem site)", ""]
    linhas += [f"- [{r['name']}]({r['html_url']})" for r in candidatos] or ["- Nenhum."]
    linhas += ["", "## Sem área (ajustar em radar/radar.toml)", ""]
    linhas += [f"- {n}" for n in sem_area] or ["- Nenhum."]
    return "\n".join(linhas) + "\n"


# ---------------------------------------------------------------------------
# Gamificação
# ---------------------------------------------------------------------------

LEGENDA_XP = (
    "⚠️ **XP conta projetos públicos; não é nota de habilidade.** "
    "Projetos privados (SOBER, harness) ficam fora desta contagem."
)

MARCADOR_INICIO = "<!-- jogo:inicio -->"
MARCADOR_FIM    = "<!-- jogo:fim -->"


def faixa_xp(xp: float, faixas: list[dict]) -> str:
    """Retorna o nome da faixa correspondente ao XP acumulado (campo construido)."""
    nome = faixas[0]["nome"]
    for f in faixas:
        if xp >= f["xp_min"]:
            nome = f["nome"]
    return nome


def xp_proximo_nivel(xp: float, faixas: list[dict]) -> tuple[float, float, str]:
    """Retorna (xp_atual_na_faixa, xp_necessario_na_faixa, nome_proxima_faixa).

    Se já está na última faixa, retorna (xp, xp, nome_atual).
    """
    for i, f in enumerate(faixas):
        if xp < f["xp_min"]:
            anterior = faixas[i - 1]
            return xp - anterior["xp_min"], f["xp_min"] - anterior["xp_min"], f["nome"]
    # Última faixa
    return xp - faixas[-1]["xp_min"], xp - faixas[-1]["xp_min"] + 1, faixas[-1]["nome"] + " (máx)"


def xp_total(areas: list[dict]) -> float:
    return sum(a["construido"] for a in areas)


def nivel_geral(areas: list[dict]) -> int:
    """Nível geral: média dos níveis de cada área."""
    if not areas:
        return 0
    return round(sum(a["nivel"] for a in areas) / len(areas))


def avaliar_conquistas(conquistas_cfg: list[dict]) -> list[dict]:
    """Desbloqueia uma conquista somente quando o campo 'prova' está preenchido."""
    resultado = []
    for c in conquistas_cfg:
        desbloqueada = bool(c.get("prova", "").strip())
        resultado.append({
            "id":          c["id"],
            "titulo":      c["titulo"],
            "desc":        c["desc"],
            "prova":       c.get("prova", "").strip(),
            "desbloqueada": desbloqueada,
        })
    return resultado


# ---------------------------------------------------------------------------
# SVG: barra de progresso geral
# ---------------------------------------------------------------------------

def svg_barra(nivel_geral_val: int, tema: dict, largura: int = 600) -> str:
    """SVG da barra de progresso do nível geral (claro ou escuro)."""
    altura = 48
    raio   = 8
    preench = max(4, round(largura * nivel_geral_val / 100))
    pct     = nivel_geral_val

    cor_barra = tema["cheio"]
    cor_fundo = tema["grade"]
    cor_texto = tema["texto"]
    cor_bg    = tema["fundo"]

    desc_txt = f"Barra de progresso do nível geral: {pct} de 100."

    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" height="{altura}" '
        f'viewBox="0 0 {largura} {altura}" role="img" '
        f'aria-label="{desc_txt}">\n'
        f'  <title>Progresso geral</title>\n'
        f'  <desc>{desc_txt}</desc>\n'
        f'  <rect width="{largura}" height="{altura}" rx="{raio}" fill="{cor_bg}"/>\n'
        f'  <rect x="4" y="16" width="{largura - 8}" height="16" rx="6" fill="{cor_fundo}"/>\n'
        f'  <rect x="4" y="16" width="{preench - 8}" height="16" rx="6" fill="{cor_barra}"/>\n'
        f'  <text x="{largura // 2}" y="13" text-anchor="middle" '
        f'font-family="system-ui, sans-serif" font-size="11" font-weight="600" fill="{cor_texto}">'
        f'Nível geral: {pct}/100</text>\n'
        f'</svg>\n'
    )


# ---------------------------------------------------------------------------
# SVG: árvore de talentos
# ---------------------------------------------------------------------------

_ICONES_AREA = {
    "Agentes e orquestração":        "🤖",
    "Verificação e avaliação":        "🧪",
    "Deep learning e modelos":        "🧠",
    "Dados, PLN e IA clássica":       "📊",
    "Engenharia de software":         "⚙️",
    "Infraestrutura e DevOps":        "🏗️",
    "Frontend e acessibilidade":      "🎨",
    "Computação gráfica e jogos":     "🎮",
    "Segurança":                      "🔒",
    "Produto e negócio":              "💼",
    "Tecnologia social e pesquisa":   "🌱",
}


def svg_arvore(areas: list[dict], faixas: list[dict], tema: dict) -> str:
    """SVG da árvore de talentos com as 11 áreas dispostas em três colunas."""
    n       = len(areas)
    colunas = 3
    linhas  = math.ceil(n / colunas)
    cw, ch  = 260, 80          # célula
    pad_x   = 20
    pad_y   = 54
    largura = colunas * cw + 2 * pad_x
    altura  = linhas  * ch + 2 * pad_y

    cor_bg    = tema["fundo"]
    cor_borda = tema["grade"]
    cor_texto = tema["texto"]
    cor_sub   = tema["suave"]
    cor_barra = tema["cheio"]

    desc_geral = (
        "Árvore de talentos com 11 áreas. "
        "Cada nó mostra o nome da área, o nível numérico e a faixa de XP."
    )

    partes = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{largura}" height="{altura}" '
        f'viewBox="0 0 {largura} {altura}" role="img" aria-label="{desc_geral}">',
        f'  <title>Árvore de talentos</title>',
        f'  <desc>{desc_geral}</desc>',
        f'  <rect width="{largura}" height="{altura}" rx="12" fill="{cor_bg}"/>',
        f'  <text x="{largura // 2}" y="34" text-anchor="middle" '
        f'font-family="system-ui, sans-serif" font-size="15" font-weight="700" fill="{cor_texto}">'
        f'Árvore de Talentos</text>',
    ]

    for idx, area in enumerate(areas):
        col  = idx % colunas
        linha = idx // colunas
        cx   = pad_x + col  * cw + cw  // 2
        cy   = pad_y + linha * ch

        xp   = area["construido"]
        faixa = faixa_xp(xp, faixas)
        icone = _ICONES_AREA.get(area["nome"], "●")
        nivel_val = area["nivel"]
        barra_larg = cw - 32
        preench = max(4, round(barra_larg * nivel_val / 100))

        # Caixa de fundo
        partes.append(
            f'  <rect x="{pad_x + col * cw + 6}" y="{cy + 4}" '
            f'width="{cw - 12}" height="{ch - 10}" rx="8" '
            f'fill="{cor_bg}" stroke="{cor_borda}" stroke-width="1.2"/>'
        )
        # Ícone + nome da área
        partes.append(
            f'  <text x="{cx}" y="{cy + 22}" text-anchor="middle" '
            f'font-family="system-ui, sans-serif" font-size="12" font-weight="600" fill="{cor_texto}">'
            f'{icone} {area["nome"]}</text>'
        )
        # Faixa e nível
        partes.append(
            f'  <text x="{cx}" y="{cy + 38}" text-anchor="middle" '
            f'font-family="system-ui, sans-serif" font-size="11" fill="{cor_sub}">'
            f'{faixa} · nível {nivel_val}</text>'
        )
        # Mini barra
        bx = pad_x + col * cw + 16
        by = cy + 46
        partes.append(
            f'  <rect x="{bx}" y="{by}" width="{barra_larg}" height="8" rx="4" fill="{cor_borda}"/>'
        )
        partes.append(
            f'  <rect x="{bx}" y="{by}" width="{preench}" height="8" rx="4" fill="{cor_barra}"/>'
        )
        # XP em texto
        partes.append(
            f'  <text x="{cx}" y="{cy + 68}" text-anchor="middle" '
            f'font-family="system-ui, sans-serif" font-size="10" fill="{cor_sub}">'
            f'XP: {xp:.1f}</text>'
        )

    partes.append("</svg>")
    return "\n".join(partes) + "\n"


# ---------------------------------------------------------------------------
# Geração da seção de jogo em Markdown
# ---------------------------------------------------------------------------

def secao_jogo(areas: list[dict], conquistas: list[dict], faixas: list[dict], data_hoje: str) -> str:
    """Gera o bloco Markdown entre os marcadores <!-- jogo:inicio --> e <!-- jogo:fim -->."""
    ng = nivel_geral(areas)
    xt = xp_total(areas)
    linhas: list[str] = []

    # Cabeçalho
    linhas += [
        "## 🎮 Painel de Progresso",
        "",
        LEGENDA_XP,
        "",
    ]

    # Barra de nível geral (claro/escuro)
    linhas += [
        "### Nível geral",
        "",
        "<picture>",
        '  <source media="(prefers-color-scheme: dark)" srcset="dist/jogo-barra-dark.svg">',
        '  <img alt="Barra de progresso do nível geral" src="dist/jogo-barra-light.svg">',
        "</picture>",
        "",
        f"**Nível {ng}/100** — XP total acumulado: {xt:.1f}",
        "",
    ]

    # Quests por área
    linhas += [
        "### ⚔️ Quests por área",
        "",
        "| Área | Faixa | XP | Nível | Próxima missão |",
        "|---|---|---:|---:|---|",
    ]
    for a in sorted(areas, key=lambda x: -x["construido"]):
        xp   = a["construido"]
        f    = faixa_xp(xp, faixas)
        icone = _ICONES_AREA.get(a["nome"], "●")
        linhas.append(
            f"| {icone} {a['nome']} | {f} | {xp:.1f} | {a['nivel']} | {a['proximo']} |"
        )
    linhas.append("")

    # Árvore de talentos (claro/escuro)
    linhas += [
        "### 🌳 Árvore de talentos",
        "",
        "<picture>",
        '  <source media="(prefers-color-scheme: dark)" srcset="dist/jogo-arvore-dark.svg">',
        '  <img alt="Árvore de talentos com 11 áreas mostrando nível e faixa de XP de cada uma" src="dist/jogo-arvore-light.svg">',
        "</picture>",
        "",
    ]

    # Conquistas
    linhas += [
        "### 🏆 Conquistas",
        "",
    ]
    for c in conquistas:
        if c["desbloqueada"]:
            if c["prova"].startswith("http"):
                prova_txt = f"[prova]({c['prova']})"
            else:
                prova_txt = f"prova: {c['prova']}"
            linhas.append(f"- ✅ **{c['titulo']}** — {c['desc']} ({prova_txt})")
        else:
            linhas.append(f"- 🔒 **{c['titulo']}** — {c['desc']} *(bloqueado: sem prova)*")
    linhas.append("")

    # Rodapé com data
    linhas += [
        f"<sub>Gerado automaticamente em {data_hoje} · "
        f"[como funciona](radar/radar.py)</sub>",
        "",
    ]

    return "\n".join(linhas)


def injetar_jogo_no_readme(caminho: Path, conteudo_jogo: str) -> None:
    """Reescreve apenas a seção entre os marcadores no README, preservando o resto."""
    texto = caminho.read_text(encoding="utf-8")

    novo_bloco = f"{MARCADOR_INICIO}\n{conteudo_jogo}\n{MARCADOR_FIM}"

    if MARCADOR_INICIO in texto and MARCADOR_FIM in texto:
        # Substitui o que está entre (e incluindo) os marcadores
        texto = _re.sub(
            _re.escape(MARCADOR_INICIO) + r".*?" + _re.escape(MARCADOR_FIM),
            novo_bloco,
            texto,
            flags=_re.DOTALL,
        )
    else:
        # Primeira vez: acrescenta antes da última linha (ou no final)
        texto = texto.rstrip("\n") + "\n\n" + novo_bloco + "\n"

    caminho.write_text(texto, encoding="utf-8")


def main() -> int:
    cfg   = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
    repos = json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else baixar_repos(cfg["usuario"])
    agora = datetime.now(timezone.utc)
    areas = calcular(repos, cfg, agora)

    faixas     = cfg.get("faixa", [])
    conquistas = avaliar_conquistas(cfg.get("conquista", []))

    (RAIZ / "dist").mkdir(exist_ok=True)

    # SVGs do radar (já existentes)
    for nome, tema in TEMAS.items():
        (RAIZ / "dist" / f"radar-{nome}.svg").write_text(svg(areas, tema), encoding="utf-8")

    # SVGs de gamificação (barra e árvore)
    for nome, tema in TEMAS.items():
        (RAIZ / "dist" / f"jogo-barra-{nome}.svg").write_text(
            svg_barra(nivel_geral(areas), tema), encoding="utf-8"
        )
        (RAIZ / "dist" / f"jogo-arvore-{nome}.svg").write_text(
            svg_arvore(areas, faixas, tema), encoding="utf-8"
        )

    # RADAR.md (já existente)
    (RAIZ / "RADAR.md").write_text(relatorio(areas, repos), encoding="utf-8")

    # Seção de jogo no README.md
    data_hoje = agora.date().isoformat()
    conteudo_jogo = secao_jogo(areas, conquistas, faixas, data_hoje)
    injetar_jogo_no_readme(RAIZ / "README.md", conteudo_jogo)

    print(json.dumps({a["nome"]: a["nivel"] for a in areas}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
