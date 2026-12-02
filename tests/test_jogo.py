"""Testes do gerador de gamificação — roda offline, sem rede.

Cobre:
- Cálculo de XP (pontos acumulados por repositório fictício)
- Faixa de XP correta por nível
- Conquista bloqueada quando não há prova
- Conquista desbloqueada quando há prova
- Legenda honesta presente na seção gerada
- Nível geral como média dos níveis de área
"""

from __future__ import annotations

import sys
import textwrap
from datetime import datetime, timezone
from pathlib import Path

import pytest

# Coloca o pacote radar no path sem instalação
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from radar.radar import (
    LEGENDA_XP,
    avaliar_conquistas,
    calcular,
    faixa_xp,
    nivel_geral,
    secao_jogo,
    xp_total,
)

# ---------------------------------------------------------------------------
# Repositórios fictícios
# ---------------------------------------------------------------------------

AGORA = datetime(2026, 12, 1, 12, 0, 0, tzinfo=timezone.utc)

# Repositório recente (< 90 dias de AGORA), próprio, médio
REPO_RECENTE = {
    "name": "blackboard-mcp",
    "description": "MCP server for agents",
    "topics": ["mcp", "agent"],
    "language": "Python",
    "fork": False,
    "archived": False,
    "private": False,
    "pushed_at": "2026-11-20T10:00:00Z",
    "size": 1024,
    "homepage": "",
    "html_url": "https://github.com/Lucasdoreac/blackboard-mcp",
}

# Repositório antigo, fork
REPO_FORK = {
    "name": "some-eval-framework",
    "description": "evaluation framework fork",
    "topics": ["eval"],
    "language": "Python",
    "fork": True,
    "archived": False,
    "private": False,
    "pushed_at": "2024-01-01T00:00:00Z",
    "size": 512,
    "homepage": "",
    "html_url": "https://github.com/Lucasdoreac/some-eval-framework",
}

# Repositório privado — deve ser ignorado
REPO_PRIVADO = {
    "name": "sober",
    "description": "private assistant",
    "topics": [],
    "language": "Python",
    "fork": False,
    "archived": False,
    "private": True,
    "pushed_at": "2026-11-01T00:00:00Z",
    "size": 2048,
    "homepage": "",
    "html_url": "https://github.com/Lucasdoreac/sober",
}

REPOS_FICTICIOS = [REPO_RECENTE, REPO_FORK, REPO_PRIVADO]

# Configuração mínima com as mesmas áreas do radar.toml (apenas 2 para simplificar)
CFG_MINIMO = {
    "usuario": "teste",
    "area": [
        {
            "nome": "Agentes e orquestração",
            "chaves": ["agent", "mcp"],
            "proximo": "Publique um MCP com testes.",
        },
        {
            "nome": "Verificação e avaliação",
            "chaves": ["eval"],
            "proximo": "Monte evals com 10 casos.",
        },
    ],
    "ajustes": {
        "blackboard-mcp": ["Agentes e orquestração"],
        "some-eval-framework": ["Verificação e avaliação"],
    },
    "faixa": [
        {"xp_min": 0,  "nome": "Recruta"},
        {"xp_min": 3,  "nome": "Aprendiz"},
        {"xp_min": 8,  "nome": "Artesão"},
        {"xp_min": 18, "nome": "Especialista"},
        {"xp_min": 35, "nome": "Mestre"},
    ],
    "conquista": [
        {
            "id": "gate_verde",
            "titulo": "Primeiro gate verde",
            "desc": "PR passou em todos os testes.",
            "prova": "",  # sem prova → bloqueado
        },
        {
            "id": "mcp_publico",
            "titulo": "Primeiro servidor MCP público",
            "desc": "blackboard-mcp publicado.",
            "prova": "https://github.com/Lucasdoreac/blackboard-mcp",
        },
    ],
}


# ---------------------------------------------------------------------------
# Testes de XP e cálculo
# ---------------------------------------------------------------------------

class TestXP:
    def test_repo_privado_nao_conta(self):
        """Repositório privado não entra no XP de nenhuma área."""
        areas = calcular(REPOS_FICTICIOS, CFG_MINIMO, AGORA)
        # sober é privado: não pode estar em nenhuma área
        for a in areas:
            nomes = [r["name"] for r in a["repos"]]
            assert "sober" not in nomes, f"'sober' (privado) apareceu em '{a['nome']}'"

    def test_repo_proprio_tem_mais_xp_que_fork(self):
        """Repo próprio soma XP inteiro; fork soma metade."""
        areas = calcular(REPOS_FICTICIOS, CFG_MINIMO, AGORA)
        agentes = next(a for a in areas if a["nome"] == "Agentes e orquestração")
        verific = next(a for a in areas if a["nome"] == "Verificação e avaliação")
        # blackboard-mcp é próprio e recente → pontos > fork antigo
        assert agentes["construido"] > verific["construido"] * 2, (
            f"esperado agentes ({agentes['construido']:.2f}) > 2× verificação "
            f"({verific['construido']:.2f})"
        )

    def test_xp_total_exclui_privado(self):
        """XP total só conta repos públicos."""
        areas_com = calcular(REPOS_FICTICIOS, CFG_MINIMO, AGORA)
        # Sem o repositório privado deve dar o mesmo resultado
        repos_sem_privado = [r for r in REPOS_FICTICIOS if not r["private"]]
        areas_sem = calcular(repos_sem_privado, CFG_MINIMO, AGORA)
        assert xp_total(areas_com) == xp_total(areas_sem)


# ---------------------------------------------------------------------------
# Testes de faixa de XP
# ---------------------------------------------------------------------------

class TestFaixa:
    FAIXAS = CFG_MINIMO["faixa"]

    def test_xp_zero_e_recruta(self):
        assert faixa_xp(0.0, self.FAIXAS) == "Recruta"

    def test_xp_abaixo_do_limite_e_recruta(self):
        assert faixa_xp(2.9, self.FAIXAS) == "Recruta"

    def test_xp_no_limite_vira_aprendiz(self):
        assert faixa_xp(3.0, self.FAIXAS) == "Aprendiz"

    def test_xp_alto_e_mestre(self):
        assert faixa_xp(100.0, self.FAIXAS) == "Mestre"

    def test_xp_artesao(self):
        assert faixa_xp(10.0, self.FAIXAS) == "Artesão"


# ---------------------------------------------------------------------------
# Testes de conquistas
# ---------------------------------------------------------------------------

class TestConquistas:
    def test_conquista_sem_prova_fica_bloqueada(self):
        conquistas = avaliar_conquistas(CFG_MINIMO["conquista"])
        gate = next(c for c in conquistas if c["id"] == "gate_verde")
        assert not gate["desbloqueada"], "gate_verde não tem prova, deve ficar bloqueado"

    def test_conquista_com_prova_e_desbloqueada(self):
        conquistas = avaliar_conquistas(CFG_MINIMO["conquista"])
        mcp = next(c for c in conquistas if c["id"] == "mcp_publico")
        assert mcp["desbloqueada"], "mcp_publico tem prova, deve estar desbloqueado"

    def test_conquista_bloqueada_nao_inventada(self):
        """A conquista bloqueada aparece no conteúdo mas sem a prova inventada."""
        conquistas = avaliar_conquistas(CFG_MINIMO["conquista"])
        areas = calcular(REPOS_FICTICIOS, CFG_MINIMO, AGORA)
        secao = secao_jogo(areas, conquistas, CFG_MINIMO["faixa"], "2026-12-01")
        # deve aparecer como bloqueado
        assert "🔒" in secao and "gate_verde" not in secao.lower().replace("gate_verde", "")
        # a linha da conquista bloqueada deve conter "(bloqueado"
        for linha in secao.splitlines():
            if "Primeiro gate verde" in linha:
                assert "bloqueado" in linha.lower(), (
                    f"conquista sem prova não está marcada como bloqueada: {linha!r}"
                )


# ---------------------------------------------------------------------------
# Testes da seção gerada
# ---------------------------------------------------------------------------

class TestSecaoJogo:
    def _gerar(self):
        areas = calcular(REPOS_FICTICIOS, CFG_MINIMO, AGORA)
        conquistas = avaliar_conquistas(CFG_MINIMO["conquista"])
        return secao_jogo(areas, conquistas, CFG_MINIMO["faixa"], "2026-12-01")

    def test_legenda_presente(self):
        """A legenda honesta de XP deve aparecer na seção."""
        secao = self._gerar()
        assert "XP conta projetos públicos" in secao, "legenda de XP ausente"
        assert "não é nota de habilidade" in secao, "ressalva de habilidade ausente"

    def test_legenda_menciona_privados(self):
        """A legenda deve mencionar projetos privados explicitamente."""
        secao = self._gerar()
        assert "Projetos privados" in secao or "privados" in secao.lower()

    def test_todas_as_areas_presentes(self):
        """Todas as áreas configuradas devem aparecer na tabela de quests."""
        secao = self._gerar()
        for a in CFG_MINIMO["area"]:
            assert a["nome"] in secao, f"área '{a['nome']}' ausente na seção"

    def test_nivel_geral_e_media(self):
        """Nível geral é a média dos níveis de área."""
        areas = calcular(REPOS_FICTICIOS, CFG_MINIMO, AGORA)
        esperado = round(sum(a["nivel"] for a in areas) / len(areas))
        assert nivel_geral(areas) == esperado

    def test_conquista_desbloqueada_tem_link(self):
        """Conquista desbloqueada com URL deve exibir link."""
        secao = self._gerar()
        assert "blackboard-mcp" in secao
        assert "https://github.com/Lucasdoreac/blackboard-mcp" in secao

    def test_marcadores_no_readme(self, tmp_path):
        """injetar_jogo_no_readme deve substituir o conteúdo entre os marcadores."""
        from radar.radar import MARCADOR_FIM, MARCADOR_INICIO, injetar_jogo_no_readme

        readme = tmp_path / "README.md"
        readme.write_text(
            textwrap.dedent("""\
                # Meu README

                Texto antes.

                <!-- jogo:inicio -->
                conteúdo antigo
                <!-- jogo:fim -->

                Texto depois.
            """),
            encoding="utf-8",
        )
        injetar_jogo_no_readme(readme, "NOVO CONTEÚDO")
        resultado = readme.read_text(encoding="utf-8")

        assert "NOVO CONTEÚDO" in resultado
        assert "conteúdo antigo" not in resultado
        assert "Texto antes." in resultado
        assert "Texto depois." in resultado
        # Marcadores devem persistir
        assert MARCADOR_INICIO in resultado
        assert MARCADOR_FIM in resultado

    def test_inserir_marcadores_quando_ausentes(self, tmp_path):
        """Se o README não tem marcadores, a seção é adicionada ao final."""
        from radar.radar import MARCADOR_FIM, MARCADOR_INICIO, injetar_jogo_no_readme

        readme = tmp_path / "README.md"
        readme.write_text("# Sem marcadores\n\nTexto original.\n", encoding="utf-8")
        injetar_jogo_no_readme(readme, "SEÇÃO NOVA")
        resultado = readme.read_text(encoding="utf-8")

        assert MARCADOR_INICIO in resultado
        assert MARCADOR_FIM in resultado
        assert "SEÇÃO NOVA" in resultado
        assert "Texto original." in resultado
