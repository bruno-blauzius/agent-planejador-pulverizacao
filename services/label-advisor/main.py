"""Extrai a grade de agrotóxicos do pessegueiro (Embrapa) em registros estruturados.

Por que não usar o TableFormer do docling: o PDF tem a praga em células mescladas
na vertical, com texto girado 90°, que continuam de uma página para a outra. O
modelo de estrutura descartava essas colunas, grudava o nome da praga na marca
comercial ou deslocava valores. O PDF, porém, tem camada de texto e grade
vetorial, então a tabela é reconstruída pela geometria: as linhas da grade
definem colunas, linhas da tabela e blocos de praga, e o texto é lido dentro de
cada célula. É determinístico, e nenhum número passa por OCR ou LLM.
"""

import csv
import re
from collections.abc import Callable
from dataclasses import asdict, dataclass, fields
from pathlib import Path

import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_raw
import requests

URL = (
    "https://www.embrapa.br/documents/1355300/25974941/"
    "Grade+de+Agrot%C3%B3xicos+para+a+Cultura+do+Pessegueiro.pdf/"
    "1f902cd1-a1fb-21a8-16e7-3f4d838540a1"
)
LOCAL_FILE = Path("grade_agrotoxicos_pessegueiro.pdf")
OUTPUT_CSV = Path("grade_agrotoxicos_pessegueiro.csv")

# Geometria, em pontos do PDF (1/72 pol.).
LINE_THICKNESS_MAX = 2.0  # traço mais grosso que isso não é linha de grade
MIN_SEGMENT_LENGTH = 3.0
MIN_COLUMN_BORDER_LENGTH = 100.0  # descarta traços verticais decorativos e do logotipo
COORD_TOLERANCE = 1.5
CELL_PADDING = 0.8  # evita capturar texto da célula vizinha
SECTION_TITLE_HEIGHT = 30.0  # faixa acima da tabela onde fica o título da seção
PAGE_HEADER_HEIGHT = 40.0  # faixa no topo da página com "...PARA A CULTURA DO <CULTURA>"

# A cultura não é coluna da tabela: vale para o documento e está no cabeçalho de cada página.
CROP_PATTERN = re.compile(r"CULTURA\s+D[OA]S?\s+(.+)$", re.IGNORECASE)

COLUMN_COUNT = 12
COMMON_NAME_COL, SCIENTIFIC_NAME_COL, TRADE_NAME_COL = 0, 1, 2
HEADER_MARKER = "Marca comercial"
PDFIUM_LINE_BREAK_HYPHEN = "\x02"


@dataclass(frozen=True)
class Box:
    left: float
    bottom: float
    right: float
    top: float

    @property
    def center_x(self) -> float:
        return (self.left + self.right) / 2

    @property
    def center_y(self) -> float:
        return (self.bottom + self.top) / 2


@dataclass(frozen=True)
class ProductRecord:
    """Uma linha da grade: um produto registrado para uma praga."""

    page: int
    crop: str
    section: str
    pest_common_name: str
    pest_scientific_name: str
    trade_name: str
    active_ingredient: str
    dosage: str
    spray_volume_per_ha: str
    toxicological_class: str
    environmental_class: str
    application_interval_days: str
    pre_harvest_interval_days: str
    mode_of_action: str
    manufacturer: str

    def to_rag_text(self, source: str) -> str:
        """Texto autocontido para indexar: cada chunk responde sozinho."""
        return (
            f"Cultura: {self.crop} | Categoria: {self.section} | "
            f"Praga: {self.pest_common_name} ({self.pest_scientific_name}) | "
            f"Marca comercial: {self.trade_name} | Princípio ativo: {self.active_ingredient} | "
            f"Dose: {self.dosage} | Volume de calda/ha: {self.spray_volume_per_ha} | "
            f"Classe toxicológica: {self.toxicological_class} | "
            f"Classe ambiental: {self.environmental_class} | "
            f"Intervalo de aplicação (dias): {self.application_interval_days or '-'} | "
            f"Intervalo de segurança (dias): {self.pre_harvest_interval_days or '-'} | "
            f"Modo de ação: {self.mode_of_action or '-'} | Fabricante: {self.manufacturer} | "
            f"Fonte: {source}, página {self.page}"
        )


@dataclass
class CarriedContext:
    """O que continua de uma página para a outra: cultura, seção e praga em aberto."""

    crop: str = ""
    section: str = ""
    pest_common_name: str = ""
    pest_scientific_name: str = ""


def download_file(url: str, local_file: Path) -> None:
    with requests.get(url, stream=True, timeout=60) as response:
        response.raise_for_status()
        with open(local_file, "wb") as f:
            for chunk in response.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)


def clean_text(text: str) -> str:
    # O pdfium marca o hífen de quebra de linha com \x02 ("Pulgão\x02verde").
    text = text.replace(PDFIUM_LINE_BREAK_HYPHEN, "-")
    # Hífen no fim da linha une a palavra; no texto girado a quebra vira espaço
    # ("Ácaro- vermelho"). Só quando colado a uma letra ou dígito, para não
    # mexer em "Bio Controle - Métodos".
    text = re.sub(r"(?<=\w)-\s+(?=\w)", "-", text)
    return re.sub(r"\s+", " ", text).strip()


def cluster(values: list[float], tolerance: float) -> list[float]:
    """Agrupa coordenadas próximas (traços duplicados ou com espessura)."""
    groups: list[list[float]] = []
    for value in sorted(values):
        if groups and value - groups[-1][-1] <= tolerance:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [sum(group) / len(group) for group in groups]


def read_grid_segments(page: pdfium.PdfPage) -> tuple[list[Box], list[Box]]:
    horizontal: list[Box] = []
    vertical: list[Box] = []
    for obj in page.get_objects(filter=[pdfium_raw.FPDF_PAGEOBJ_PATH]):
        box = Box(*obj.get_bounds())
        width, height = box.right - box.left, box.top - box.bottom
        if height <= LINE_THICKNESS_MAX and width >= MIN_SEGMENT_LENGTH:
            horizontal.append(box)
        elif width <= LINE_THICKNESS_MAX and height >= MIN_SEGMENT_LENGTH:
            vertical.append(box)
    return horizontal, vertical


def find_column_borders(vertical: list[Box], page_number: int) -> list[float]:
    borders = cluster([segment.center_x for segment in vertical], COORD_TOLERANCE)
    length_by_border = {
        border: sum(
            s.top - s.bottom for s in vertical if abs(s.center_x - border) <= COORD_TOLERANCE
        )
        for border in borders
    }
    borders = [b for b in borders if length_by_border[b] >= MIN_COLUMN_BORDER_LENGTH]
    if len(borders) != COLUMN_COUNT + 1:
        raise ValueError(
            f"page {page_number}: expected {COLUMN_COUNT + 1} column borders, found {len(borders)}"
        )
    return borders


def row_bands(horizontal: list[Box], x: float, table: Box) -> list[tuple[float, float]]:
    """Faixas (topo, base) delimitadas pelas linhas horizontais que cruzam x."""
    ys = [
        s.center_y
        for s in horizontal
        if s.left - COORD_TOLERANCE <= x <= s.right + COORD_TOLERANCE
        and table.bottom - COORD_TOLERANCE <= s.center_y <= table.top + COORD_TOLERANCE
    ]
    borders = sorted(cluster(ys, COORD_TOLERANCE), reverse=True)
    # Pares de bordas adjacentes; a última borda não tem par, então o zip truncar é intencional.
    return list(zip(borders, borders[1:], strict=False))


def band_containing(bands: list[tuple[float, float]], y: float) -> tuple[float, float] | None:
    return next(((top, bottom) for top, bottom in bands if bottom <= y <= top), None)


def read_cell(
    textpage: pdfium.PdfTextPage, left: float, right: float, top: float, bottom: float
) -> str:
    return clean_text(
        textpage.get_text_bounded(
            left + CELL_PADDING, bottom + CELL_PADDING, right - CELL_PADDING, top - CELL_PADDING
        )
    )


def read_crop(textpage: pdfium.PdfTextPage, page: pdfium.PdfPage) -> str:
    """Cultura do cabeçalho da página ("...CULTURA DO PESSEGUEIRO" -> "Pessegueiro")."""
    width, height = page.get_size()
    header = clean_text(textpage.get_text_bounded(0, height - PAGE_HEADER_HEIGHT, width, height))
    match = CROP_PATTERN.search(header)
    return match.group(1).strip().capitalize() if match else ""


def extract_page(
    page: pdfium.PdfPage, page_number: int, carried: CarriedContext
) -> list[ProductRecord]:
    textpage = page.get_textpage()
    horizontal, vertical = read_grid_segments(page)
    columns = find_column_borders(vertical, page_number)
    table_verticals = [
        s
        for s in vertical
        if columns[0] - COORD_TOLERANCE <= s.center_x <= columns[-1] + COORD_TOLERANCE
    ]
    table = Box(
        columns[0],
        min(s.bottom for s in table_verticals),
        columns[-1],
        max(s.top for s in table_verticals),
    )

    # Título da seção ("INSETICIDAS E ACARICIDAS"...) fica à esquerda, logo acima da tabela;
    # o cabeçalho da página fica à direita, por isso a faixa vai só até o meio.
    title = read_cell(
        textpage, table.left, table.center_x, table.top + SECTION_TITLE_HEIGHT, table.top
    )
    if title:
        carried.section = title

    crop = read_crop(textpage, page)
    if crop:
        carried.crop = crop
    if not carried.crop:
        raise ValueError(f"page {page_number}: crop not found in page header")

    def column_center(index: int) -> float:
        return (columns[index] + columns[index + 1]) / 2

    def merged_cell_reader(column: int) -> Callable[[float], str]:
        """Lê a célula mesclada da coluna que cobre a altura y.

        Cada coluna de praga tem seus próprios blocos: na página 2, "Cochonilha"
        cobre duas linhas, mas o nome científico muda a cada linha. Bloco vazio
        devolve "" e significa praga que continua da página anterior.
        """
        blocks = row_bands(horizontal, column_center(column), table)

        def read(y: float) -> str:
            block = band_containing(blocks, y)
            if block is None:
                return ""
            return read_cell(textpage, columns[column], columns[column + 1], *block)

        return read

    read_common_name = merged_cell_reader(COMMON_NAME_COL)
    read_scientific_name = merged_cell_reader(SCIENTIFIC_NAME_COL)

    records: list[ProductRecord] = []
    for top, bottom in row_bands(horizontal, column_center(TRADE_NAME_COL), table):
        cells = [
            read_cell(textpage, columns[i], columns[i + 1], top, bottom)
            for i in range(TRADE_NAME_COL, COLUMN_COUNT)
        ]
        if not cells[0] or cells[0] == HEADER_MARKER:
            continue

        row_center = (top + bottom) / 2
        carried.pest_common_name = read_common_name(row_center) or carried.pest_common_name
        carried.pest_scientific_name = (
            read_scientific_name(row_center) or carried.pest_scientific_name
        )

        records.append(
            ProductRecord(
                page_number,
                carried.crop,
                carried.section,
                carried.pest_common_name,
                carried.pest_scientific_name,
                *cells,
            )
        )
    return records


def extract_records(pdf_path: Path) -> list[ProductRecord]:
    pdf = pdfium.PdfDocument(pdf_path)
    carried = CarriedContext()
    records: list[ProductRecord] = []
    for index in range(len(pdf)):
        records.extend(extract_page(pdf[index], index + 1, carried))
    return records


def write_csv(records: list[ProductRecord], output: Path) -> None:
    with open(output, "w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=[field.name for field in fields(ProductRecord)])
        writer.writeheader()
        writer.writerows(asdict(record) for record in records)


def main() -> None:
    if not LOCAL_FILE.exists():
        download_file(URL, LOCAL_FILE)

    records = extract_records(LOCAL_FILE)
    write_csv(records, OUTPUT_CSV)

    for record in records:
        print(record.to_rag_text(LOCAL_FILE.name))
    print(f"\n{len(records)} records written to {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
