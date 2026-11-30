from io import BytesIO
from xml.sax.saxutils import escape


def _graph_nodes(graph: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    return (
        [str(value)[:64] for value in graph.get("technology", [])[:12]],
        [str(value)[:64] for value in graph.get("business", [])[:12]],
    )


def _add_docx_graph(document, graph: dict[str, list[str]]) -> None:
    from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT

    technologies, business = _graph_nodes(graph)
    technology_nodes = technologies or ["No concepts recorded"]
    business_nodes = business or ["No topics recorded"]
    row_count = max(len(technology_nodes), len(business_nodes), 1)
    table = document.add_table(rows=row_count + 1, cols=3)
    table.style = "Table Grid"
    for cell, title in zip(table.rows[0].cells, ("Technology stack", "Meeting discussion", "Business topics")):
        cell.text = title
        for paragraph in cell.paragraphs:
            for run in paragraph.runs:
                run.bold = True
    for index in range(row_count):
        table.cell(index + 1, 0).text = technologies[index] if index < len(technologies) else ""
        table.cell(index + 1, 2).text = business[index] if index < len(business) else ""
    center = table.cell(1, 1)
    if row_count > 1:
        center = center.merge(table.cell(row_count, 1))
    center.text = "Meeting\nconcept map"
    center.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    document.add_paragraph("Concepts are grouped from transcript mentions; links show grouping, not cause and effect.")
    if not technologies:
        table.cell(1, 0).text = "No technology concepts recorded"
    if not business:
        table.cell(1, 2).text = "No business topics recorded"


def _pdf_graph(width: float, graph: dict[str, list[str]]):
    from reportlab.graphics.shapes import Drawing, Line, Rect, String
    from reportlab.lib import colors

    technologies, business = _graph_nodes(graph)
    row_count = max(len(technologies), len(business), 1)
    row_height = 34
    height = 58 + row_count * row_height
    drawing = Drawing(width, height)
    node_width = min(142, width * 0.31)
    center_width = min(110, width * 0.25)
    left_x = 0
    center_x = (width - center_width) / 2
    right_x = width - node_width
    center_y = height / 2 - 14

    drawing.add(String(left_x, height - 15, "TECHNOLOGY", fontSize=8, fillColor=colors.HexColor("#1e40af")))
    drawing.add(String(right_x, height - 15, "BUSINESS", fontSize=8, fillColor=colors.HexColor("#92400e")))
    for index in range(row_count):
        y = height - 42 - index * row_height
        if index < len(technologies):
            drawing.add(Line(center_x, center_y, left_x + node_width, y, strokeColor=colors.HexColor("#93c5fd")))
        if index < len(business):
            drawing.add(Line(center_x + center_width, center_y, right_x, y, strokeColor=colors.HexColor("#fcd34d")))

    def add_node(x: float, y: float, label: str, fill: str, stroke: str) -> None:
        drawing.add(Rect(x, y - 11, node_width, 23, fillColor=colors.HexColor(fill), strokeColor=colors.HexColor(stroke)))
        drawing.add(String(x + 5, y - 3, label[:25], fontSize=7, fillColor=colors.HexColor("#172033")))

    for index, label in enumerate(technology_nodes):
        add_node(left_x, height - 42 - index * row_height, label, "#eff6ff", "#bfdbfe")
    for index, label in enumerate(business_nodes):
        add_node(right_x, height - 42 - index * row_height, label, "#fffbeb", "#fde68a")

    drawing.add(Rect(center_x, center_y - 14, center_width, 28, fillColor=colors.HexColor("#eef2ff"), strokeColor=colors.HexColor("#a5b4fc")))
    drawing.add(String(center_x + 8, center_y - 3, "Meeting discussion", fontSize=7, fillColor=colors.HexColor("#3730a3")))
    return drawing


def render_report(lines: list[str], extension: str, diagram: dict[str, list[str]] | None = None) -> bytes:
    buffer = BytesIO()
    if extension == "docx":
        from docx import Document

        document = Document()
        for line in lines:
            if line.startswith("# "):
                document.add_heading(line[2:], level=0)
            elif line.startswith("## "):
                document.add_heading(line[3:], level=1)
                if diagram and line == "## Technology and business concept map":
                    _add_docx_graph(document, diagram)
            elif line:
                document.add_paragraph(line)
        document.save(buffer)
    elif extension == "pdf":
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.platypus import Paragraph, SimpleDocTemplate

        styles = getSampleStyleSheet()
        document = SimpleDocTemplate(buffer)
        paragraphs = []
        for line in lines:
            style = "Title" if line.startswith("# ") else "Heading2" if line.startswith("## ") else "BodyText"
            if line:
                paragraphs.append(Paragraph(escape(line.removeprefix("## ").removeprefix("# ")), styles[style]))
                if diagram and line == "## Technology and business concept map":
                    paragraphs.append(_pdf_graph(document.width, diagram))
                    paragraphs.append(Paragraph(
                        "Concepts are grouped from transcript mentions; links show grouping, not cause and effect.",
                        styles["BodyText"],
                    ))
        document.build(paragraphs)
    else:
        return "\n".join(lines).encode()
    return buffer.getvalue()
