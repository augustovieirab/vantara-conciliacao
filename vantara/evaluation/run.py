"""Executa a avaliação inteira: conjunto dourado (data pack) + casos adversariais."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

from ..ingest import ingest
from ..matching import MatchRun, load_config, match
from ..matching.__main__ import FILES
from ..matching.report import divergencias_briefing, load_golden
from .cases import Resultado, rodar_todos
from .metrics import Metricas, Veredito, calcular, vereditos_dourado

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GOLDEN = ROOT / "golden" / "gabarito_briefing.yaml"


@dataclass(frozen=True)
class Avaliacao:
    run: MatchRun
    quarentena: dict
    ing: dict
    dourado: list[Veredito]
    m_dourado: Metricas
    adversariais: list[Resultado]
    m_adversarial: Metricas              # só os casos de casamento (têm veredito)
    m_total: Metricas
    hashes: dict[str, str]
    config_sha: str
    divergencias: tuple[str, ...] = ()      # onde o gabarito dourado difere do briefing por decisão do autor

    @property
    def falhas_inesperadas(self) -> list[Resultado]:
        return [r for r in self.adversariais if r.situacao == "FALHA INESPERADA"]

    @property
    def falhas_conhecidas(self) -> list[Resultado]:
        return [r for r in self.adversariais if r.situacao == "falha conhecida"]


def avaliar(pack: Path, golden_path: Path | str | None = None, config_path: str | None = None) -> Avaliacao:
    pack = Path(pack)
    golden = load_golden(golden_path or DEFAULT_GOLDEN)
    ing = {s: ingest(pack / n, s) for s, n in FILES.items()}
    run = match(ing["protheus"].records + ing["omie"].records, ing["itau_extrato"].records, load_config(config_path))
    dourado = vereditos_dourado(run, golden)
    adv = rodar_todos(pack)
    vs = [r.veredito for r in adv if r.veredito is not None]
    cfg_file = Path(config_path) if config_path else ROOT / "config" / "matching.yaml"
    return Avaliacao(run, {s: len(r.quarantined) for s, r in ing.items() if r.quarantined}, ing, dourado,
                     calcular(dourado), adv, calcular(vs), calcular(dourado + vs),
                     {n: hashlib.sha256((pack / n).read_bytes()).hexdigest() for n in FILES.values()},
                     hashlib.sha256(cfg_file.read_bytes()).hexdigest(), tuple(divergencias_briefing(golden)))
