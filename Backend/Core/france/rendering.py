# Provisional French paper layout measured from the 2026 Métropole NSI paper.

import re
from decimal import Decimal
from functools import partial
from math import atan2, cos, pi, sin
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.graphics.shapes import Circle, Drawing, Line, Polygon, Rect, String
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    KeepTogether,
    PageBreak,
    Paragraph,
    Preformatted,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from Backend.Core.fonts import register_fonts
from Backend.Core.france.code_fences import fenced_parts
from Backend.Core.france.code_layout import (
    CODE_FENCE_PATTERN,
    LEFT_MARGIN,
    RIGHT_MARGIN,
    code_layout,
    require_code_width,
)
from Backend.Core.france.graph_layout import graph_layout
from Backend.Core.france.inline_prose import inline_markup
from Backend.Core.france.nsi import (
    LANGUAGE_RUBRIC_2027,
    NSIExercise,
    NSITableMaterial,
    NSIWeightedGraphMaterial,
)
from Backend.Core.france.print_policy import (
    INTERNAL_REVIEW_POLICIES,
    V34_CORRECTION_GUIDANCE,
    V34_CREDIT_NOTICE,
    V34_FOOTER,
    V34_REVIEW_NOTICE,
    V36_FOREIGN_EDGE_PRINT_POLICIES,
    V36_GENERIC_TABLE_PRINT_POLICIES,
    V36_INLINE_PRINT_POLICIES,
    V36_PRINT_POLICY,
    V36_READABLE_PRINT_POLICIES,
)

WHOLE_CASE_KINDS = frozenset(
    {
        "database_case_contract",
        "tree_case_contract",
        "system_case_contract",
        "expression_synthesis_contract",
        "postfix_synthesis_contract",
        "loan_case_contract",
        "round_robin_case_contract",
        "curriculum_database_case_contract",
        "directory_case_contract",
        "allocation_case_contract",
        "channel_case_contract",
    }
)


# Remove source Markdown delimiters without mutating replayable rubric data.
def printable_database_criterion(criterion: str) -> str:
    return " ".join(re.sub(r"```(?:sql|python)?", " ", criterion).split())


# Refer to blank scaffolds in the subject; retain every other code example.
#
# V34 corrections already print the complete solution below the prompt.
# Repeating a long blank program separates that solution from its credits in
# enlarged print. Faulty programs are evidence and must remain visible.
def correction_prompt(text: str) -> str:
    def replace(match: re.Match[str]) -> str:
        if re.search(r"__[A-Z][A-Z0-9_]*__", match.group()):
            return "Le code à compléter figure dans le sujet."
        return match.group()

    return re.sub(r"```(?:python|sql)?[^`]*```", replace, text)


# Escape prose and bind French punctuation, never executable listings.
def french_prose_markup(text: str, *, inline: bool = False) -> str:
    text = re.sub(r"[ \t]+([?!;:»])", "\u00a0\\1", text)
    text = re.sub(r"«[ \t]+", "«\u00a0", text)
    return inline_markup(text) if inline else escape(text).replace("\n", "<br/>")


def exercise_scope_text(title: str) -> str:
    scope = title.strip().rstrip(".")
    if scope.lower().startswith("cet exercice"):
        return f"{scope}."
    return f"Thème de l'exercice : « {scope} »."


def structured_material(
    material: NSITableMaterial | NSIWeightedGraphMaterial,
    *,
    body: ParagraphStyle,
    bold_font: str,
    regular_font: str,
    available_width: float,
    show_id: bool = True,
    balance_columns: bool = False,
    modern_graph: bool = False,
    avoid_foreign_graph_edges: bool = False,
    large_print: bool = False,
    generic_tables: bool = False,
    content_widths: bool = False,
):
    heading = (
        f"{material.title} — {material.id}"
        if show_id and isinstance(material, NSITableMaterial)
        else material.title
    )
    title = Paragraph(escape(heading), body)
    if isinstance(material, NSITableMaterial):
        return _table_material(
            material,
            title,
            body,
            bold_font,
            available_width,
            generic_tables=generic_tables,
            content_widths=content_widths,
            balance_columns=balance_columns,
        )
    if modern_graph:
        drawing = _modern_graph(
            material, large_print, available_width, avoid_foreign_graph_edges
        )
    else:
        drawing = _legacy_graph(
            material, available_width, body, regular_font, bold_font
        )
    return KeepTogether([title, Spacer(1, 4), drawing, Spacer(1, 10)])


def _table_material(
    material: NSITableMaterial,
    title: Paragraph,
    body: ParagraphStyle,
    bold_font: str,
    available_width: float,
    *,
    generic_tables: bool,
    content_widths: bool,
    balance_columns: bool,
) -> KeepTogether:
    rows = [
        [Paragraph(escape(value), body) for value in material.columns],
        *[[Paragraph(escape(value), body) for value in row] for row in material.rows],
    ]
    route_trace_table = not generic_tables and material.id in (
        "trace_initial",
        "trace_fermeture",
    )
    two_outage_table = not generic_tables and material.id == "route_double_fermeture"
    column_widths = (
        [available_width * 0.3, *([available_width * 0.7 / 6] * 6)]
        if route_trace_table
        else [available_width / len(material.columns)] * len(material.columns)
    )
    if (content_widths and generic_tables) or balance_columns:
        column_widths, horizontal_padding = _fit_columns(
            material,
            body,
            available_width,
            column_widths,
            flexible_padding=content_widths and generic_tables,
        )
    else:
        horizontal_padding = 5
    table = Table(
        rows,
        colWidths=column_widths,
        rowHeights=(
            [None, *([body.leading * 2 + 8] * 4)]
            if route_trace_table
            else [None, body.leading * 4 + 12]
            if two_outage_table
            else None
        ),
        repeatRows=1,
    )
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8E8E8")),
                ("FONTNAME", (0, 0), (-1, 0), bold_font),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), horizontal_padding),
                ("RIGHTPADDING", (0, 0), (-1, -1), horizontal_padding),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    from Backend.Core.france.sql_sources import sql_caption

    caption = sql_caption(material)
    return KeepTogether(
        [
            title,
            *([Paragraph(escape(caption), body)] if caption else []),
            Spacer(1, 4),
            table,
            Spacer(1, 10),
        ]
    )


def _fit_columns(
    material: NSITableMaterial,
    body: ParagraphStyle,
    available_width: float,
    column_widths: list[float],
    *,
    flexible_padding: bool,
) -> tuple[list[float], int]:
    """Preserve complete identifiers at body size whenever the table permits."""
    token_widths = [
        max(
            (
                stringWidth(word, body.fontName, body.fontSize)
                for value in (column, *(row[index] for row in material.rows))
                for word in value.split()
            ),
            default=0.0,
        )
        for index, column in enumerate(material.columns)
    ]
    if flexible_padding and all(
        width + 10 <= column_widths[index] for index, width in enumerate(token_widths)
    ):
        return column_widths, 5
    for padding in (5, 2) if flexible_padding else (5,):
        minimums = [width + 2 * padding for width in token_widths]
        spare = available_width - sum(minimums)
        if spare >= 0:
            return [width + spare / len(minimums) for width in minimums], padding
    return column_widths, 5


def _modern_graph(
    material: NSIWeightedGraphMaterial,
    large_print: bool,
    available_width: float,
    avoid_foreign_graph_edges: bool,
) -> Drawing:
    geometry = graph_layout(
        material,
        large_print,
        available_width,
        avoid_foreign_edges=avoid_foreign_graph_edges,
    )
    drawing = Drawing(geometry.width, geometry.height)
    for route in geometry.routes:
        drawing.add(Line(*route.start, *route.end, strokeWidth=1.2))
        if route.arrow:
            drawing.add(
                Polygon(
                    [value for point in route.arrow for value in point],
                    fillColor=colors.black,
                    strokeColor=colors.black,
                )
            )
    # Paint every label after the complete edge stream so a later edge
    # cannot strike through an earlier weight.
    for route in geometry.routes:
        left, bottom, right, top = route.label_box
        drawing.add(
            Rect(
                left,
                bottom,
                right - left,
                top - bottom,
                fillColor=colors.white,
                strokeColor=None,
            )
        )
        drawing.add(
            String(
                *route.label_origin,
                route.label,
                fontName=geometry.regular_font,
                fontSize=geometry.font_size,
            )
        )
    for node, (x, y) in geometry.positions.items():
        drawing.add(
            Circle(x, y, geometry.radius, fillColor=colors.white, strokeWidth=1.2)
        )
        drawing.add(
            String(
                x,
                y - geometry.font_size * 0.3,
                node,
                textAnchor="middle",
                fontName=geometry.bold_font,
                fontSize=geometry.font_size,
            )
        )
    return drawing


def _legacy_positions(
    material: NSIWeightedGraphMaterial, width: float, height: float
) -> dict[str, tuple[float, float]]:
    centre_x, centre_y = width / 2, height / 2
    radius = min(width * 0.34, height * 0.34)
    app_graph_pairs = {
        tuple(sorted(pair))
        for pair in (
            ("A", "B"),
            ("B", "C"),
            ("C", "D"),
            ("D", "E"),
            ("E", "F"),
            ("A", "C"),
            ("B", "D"),
            ("C", "E"),
            ("D", "F"),
        )
    }
    if (
        not material.directed
        and material.id == "reseau"
        and set(material.nodes) == set("ABCDEF")
        and {tuple(sorted((start, end))) for start, end, _ in material.edges}
        == app_graph_pairs
    ):
        # The app-owned E1 graph is a ladder, not a cycle. Two rows keep all
        # nine edges visible without the crossings produced by circular order.
        positions = {
            node: (width * x, height * y)
            for node, x, y in (
                ("A", 0.15, 0.75),
                ("B", 0.15, 0.25),
                ("C", 0.50, 0.75),
                ("D", 0.50, 0.25),
                ("E", 0.85, 0.75),
                ("F", 0.85, 0.25),
            )
        }
    elif (
        material.id == "directory_graph"
        and material.directed
        and set(material.nodes) == set("rabcde")
        and {(start, end) for start, end, _ in material.edges}
        == {("r", "a"), ("r", "b"), ("a", "c"), ("b", "c"), ("c", "d"), ("d", "a")}
    ):
        # Shared shortcuts form a diamond; the return arc runs above it.
        positions = {
            node: (width * x, height * y)
            for node, x, y in (
                ("r", 0.15, 0.50),
                ("a", 0.42, 0.75),
                ("b", 0.42, 0.25),
                ("c", 0.70, 0.50),
                ("d", 0.85, 0.80),
                ("e", 0.85, 0.15),
            )
        }
    else:
        positions = {
            node: (
                centre_x + radius * cos(-pi / 2 + 2 * pi * index / len(material.nodes)),
                centre_y + radius * sin(-pi / 2 + 2 * pi * index / len(material.nodes)),
            )
            for index, node in enumerate(material.nodes)
        }
    return positions


def _legacy_graph(
    material: NSIWeightedGraphMaterial,
    available_width: float,
    body: ParagraphStyle,
    regular_font: str,
    bold_font: str,
) -> Drawing:
    width = min(available_width, 440)
    height = min(280, max(180, 42 * len(material.nodes)))
    drawing = Drawing(width, height)
    positions = _legacy_positions(material, width, height)
    label_size = body.fontSize if material.id == "directory_graph" else 9
    node_size = body.fontSize if material.id == "directory_graph" else 8
    for start, end, weight in material.edges:
        x1, y1 = positions[start]
        x2, y2 = positions[end]
        drawing.add(Line(x1, y1, x2, y2, strokeWidth=1.2))
        if material.directed:
            angle = atan2(y2 - y1, x2 - x1)
            tip_x = x2 - 16 * cos(angle)
            tip_y = y2 - 16 * sin(angle)
            drawing.add(
                Polygon(
                    [
                        tip_x,
                        tip_y,
                        tip_x - 7 * cos(angle - 0.45),
                        tip_y - 7 * sin(angle - 0.45),
                        tip_x - 7 * cos(angle + 0.45),
                        tip_y - 7 * sin(angle + 0.45),
                    ],
                    fillColor=colors.black,
                    strokeColor=colors.black,
                )
            )
        label = str(weight)
        label_x = (x1 + x2) / 2 + 5
        label_y = (y1 + y2) / 2 + 5
        drawing.add(
            Rect(
                label_x - 3,
                label_y - 3,
                stringWidth(label, regular_font, label_size) + 6,
                label_size + 3,
                fillColor=colors.white,
                strokeColor=None,
            )
        )
        drawing.add(
            String(
                label_x,
                label_y,
                label,
                fontName=regular_font,
                fontSize=label_size,
            )
        )
    for node, (x, y) in positions.items():
        drawing.add(Circle(x, y, 16, fillColor=colors.white, strokeWidth=1.2))
        drawing.add(
            String(
                x,
                y - 3,
                node,
                textAnchor="middle",
                fontName=bold_font,
                fontSize=node_size,
            )
        )
    return drawing


# Never rewrite executable text to make it fit a page.
def code_listing(source: str, style: ParagraphStyle, available_width: float):
    require_code_width(source, style.fontName, style.fontSize, available_width)
    return Preformatted(source, style, dedent=0)


class _QuestionGroup(KeepTogether):
    """Keep a worked question together only when it fits a fresh frame."""

    def __init__(self, flowables, *, space_before=0):
        def flattened(items):
            for item in items:
                if isinstance(item, KeepTogether):
                    yield from flattened(item._content)
                else:
                    yield item

        # Nested KeepTogether.wrap reports a sentinel height, not its real
        # contents. A single flat group measures the actual question instead.
        super().__init__(list(flattened(flowables)))
        for item in self._content:
            if not hasattr(item, "frameAction"):
                # Space belongs to the next question, never a standalone page
                # item. Frame ignores it at a fresh top; KeepTogether excludes
                # it from the question's fresh-frame height measurement.
                item.spaceBefore = item.getSpaceBefore() + space_before
                break

    def split(self, available_width, available_height):
        if getattr(self, "_wrapInfo", None) != (available_width, available_height):
            self.wrap(available_width, available_height)
        frame = getattr(self, "_frame", None)
        if frame is not None and frame._aH < self._H:
            # KeepTogether's bounded mode releases oversized contents into
            # ordinary paragraph/table/code splitting without first forcing a
            # fresh page. It retains its own safe handling of the first item.
            self._maxHeight = frame._aH
        return super().split(available_width, available_height)


def _content_parts(text: str, print_policy: str | None):
    if print_policy in V36_INLINE_PRINT_POLICIES:
        # Preformatted splits on LF; retain logical CRLF source lines without
        # painting a carriage-return glyph. Stored source remains untouched.
        return [
            (
                part.language is not None,
                part.text.replace("\r\n", "\n")
                if part.language is not None
                else part.text,
            )
            for part in fenced_parts(text)
        ]
    return [
        (bool(index % 2), part)
        for index, part in enumerate(re.split(CODE_FENCE_PATTERN, text))
    ]


# New renders use Keldin; validators still recognise retained publisher labels.
class NumberedCanvas(Canvas):
    def __init__(self, *args, brand_name="Keldin", print_policy=None, **kwargs):
        super().__init__(*args, **kwargs)
        self._brand_name = brand_name
        self._print_policy = print_policy
        self._pages = []

    def showPage(self):
        self._pages.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._pages)
        for state in self._pages:
            self.__dict__.update(state)
            self.setFont("ExamSans", 9)
            self.drawString(
                70,
                43,
                V34_FOOTER
                if self._print_policy in INTERNAL_REVIEW_POLICIES
                else f"{self._brand_name} — entraînement non officiel — non relu",
            )
            self.setFont("ExamSans", 10)
            self.drawRightString(A4[0] - 54, 43, f"Page : {self._pageNumber} / {total}")
            super().showPage()
        super().save()


# Draw the cover from measured 2026 coordinates, with independent branding.
def draw_cover_page(
    canvas: Canvas,
    doc: SimpleDocTemplate,
    *,
    correction: bool,
    large_print: bool,
    regular_font: str,
    bold_font: str,
    italic_font: str,
    brand_name: str = "Keldin",
    print_policy: str | None = None,
) -> None:

    width, height = A4
    scale = 1.15 if large_print else 1.0

    def centred(text: str, top: float, size: float, font: str) -> None:
        canvas.setFont(font, size * scale)
        # The offset approximates the baseline used by the measured Arial source.
        canvas.drawCentredString(width / 2, height - top - size * scale, text)

    centred("BACCALAURÉAT GÉNÉRAL", 79, 20, regular_font)
    centred("ÉPREUVE D’ENSEIGNEMENT DE SPÉCIALITÉ", 136, 11, regular_font)
    centred("SESSION 2027", 203, 14, bold_font)
    centred("NUMÉRIQUE ET SCIENCES INFORMATIQUES", 297, 20, bold_font)
    centred(
        "CORRIGÉ PROPOSÉ ET BARÈME INDICATIF"
        if correction
        else (
            "SUJET D’ENTRAÎNEMENT - NON OFFICIEL"
            if print_policy in INTERNAL_REVIEW_POLICIES
            else "SUJET D’ENTRAÎNEMENT — NON OFFICIEL"
        ),
        376,
        14,
        bold_font,
    )
    centred("Durée de l’épreuve : 3 heures 30", 447, 11, regular_font)
    if correction:
        centred(
            "Document de travail pour la relecture pédagogique.", 515, 11, italic_font
        )
        centred(
            "Réponses et crédits à vérifier avant toute évaluation.",
            560,
            11,
            regular_font,
        )
    else:
        centred("L’usage de la calculatrice n’est pas autorisé.", 515, 11, italic_font)
        centred(
            "Dès que ce sujet vous est remis, assurez-vous qu’il est complet.",
            560,
            11,
            regular_font,
        )
    centred(
        V34_REVIEW_NOTICE
        if print_policy in INTERNAL_REVIEW_POLICIES
        else "Ce document doit être relu par un enseignant avant toute utilisation.",
        583,
        11,
        regular_font,
    )
    centred(
        "Évaluation : 18 points techniques et 2 points pour la maîtrise de la langue.",
        610,
        11,
        regular_font,
    )
    centred(
        "Trois exercices indépendants - corrigé proposé."
        if correction
        else "Le sujet est composé de trois exercices indépendants.",
        650,
        15,
        bold_font,
    )
    centred(
        (
            V34_CREDIT_NOTICE
            if print_policy in INTERNAL_REVIEW_POLICIES
            else "Barème et variantes à confirmer par un enseignant."
        )
        if correction
        else "Le candidat traite les trois exercices.",
        678,
        15,
        bold_font,
    )
    if not correction:
        centred("Rédigez vos réponses sur votre copie.", 715, 11, regular_font)
        centred("Recopiez et complétez les tableaux demandés.", 735, 11, regular_font)

    canvas.setTitle(
        "NSI - corrigé proposé et barème indicatif"
        if correction
        else "NSI - sujet d'entraînement non officiel"
    )
    canvas.setAuthor(brand_name)


class _AssessmentStory:
    """One document's typography, flowables and pagination rules."""

    def __init__(
        self,
        path: Path,
        exercises: list[NSIExercise],
        *,
        correction: bool,
        large_print: bool = False,
        human_readable_graph_titles: bool = False,
        coherent_material_flow: bool = False,
        compact_correction: bool = False,
        print_policy: str | None = None,
    ):
        self.exercises = exercises
        self.correction = correction
        self.large_print = large_print
        self.human_readable_graph_titles = human_readable_graph_titles
        self.coherent_material_flow = coherent_material_flow
        self.compact_correction = compact_correction
        self.print_policy = print_policy
        if (
            self.print_policy is not None
            and self.print_policy not in INTERNAL_REVIEW_POLICIES
        ):
            raise ValueError("Unknown French print policy")
        self.brand_name = "Keldin"
        self._init_styles()
        self.doc = SimpleDocTemplate(
            str(path),
            pagesize=A4,
            leftMargin=LEFT_MARGIN,
            rightMargin=RIGHT_MARGIN,
            topMargin=60,
            bottomMargin=65,
            title=(
                "NSI - corrigé proposé et barème indicatif"
                if self.correction
                else "NSI - sujet d'entraînement non officiel"
            ),
            author=self.brand_name,
            pageCompression=1,
        )
        # Platypus frames reserve six points of padding on each side.
        self.story = [Spacer(1, self.doc.height - 14), PageBreak()]
        self.v18_paper = any(
            question.verification.get("kind")
            in {
                "network_reasoning_contract",
                "network_incident_contract",
                "network_incident_timeline_contract",
            }
            for exercise in self.exercises
            for question in exercise.questions
        )
        self.v22_paper = any(
            question.verification.get("kind") == "graph_route_trace_contract"
            for exercise in self.exercises
            for question in exercise.questions
        )

    def _init_styles(self) -> None:
        faces = register_fonts("ExamSans", "ExamSans-Bold", "ExamSans-Italic")
        self.regular = faces["ExamSans"]
        self.bold = faces["ExamSans-Bold"]
        self.italic = faces["ExamSans-Italic"]
        self.layout = code_layout(self.large_print)
        mono = self.layout.font_name
        self.size = self.layout.font_size
        self.body = ParagraphStyle(
            "NSIBody",
            fontName=self.regular,
            fontSize=self.size,
            leading=self.size * 1.25,
            spaceAfter=6 if self.correction else 10,
        )
        self.heading = ParagraphStyle(
            "NSIHeading",
            parent=self.body,
            fontName=self.bold,
            fontSize=13 if not self.large_print else 17,
            leading=16 if not self.large_print else 21,
            spaceBefore=10,
            spaceAfter=8,
            keepWithNext=True,
        )
        self.exercise_heading = ParagraphStyle(
            "NSIExerciseHeading",
            parent=self.body,
            fontName=self.bold,
            alignment=1,
            fontSize=self.layout.exercise_heading_size,
            leading=18 if not self.large_print else 23,
            spaceBefore=0,
            spaceAfter=15,
            keepWithNext=True,
        )
        self.exercise_scope = ParagraphStyle(
            "NSIExerciseScope",
            parent=self.body,
            fontName=self.italic,
            spaceBefore=6,
            spaceAfter=6 if self.correction else 10,
            keepWithNext=True,
        )
        self.question_style = ParagraphStyle(
            "NSIQuestion",
            parent=self.body,
            leftIndent=30,
            firstLineIndent=0,
            bulletIndent=6,
            bulletFontName=self.regular,
            bulletFontSize=self.size,
            spaceAfter=4 if self.correction else 10,
        )
        self.question_followup = ParagraphStyle(
            "NSIQuestionFollowup",
            parent=self.body,
            leftIndent=30,
            spaceAfter=6 if self.correction else 10,
        )
        self.code = ParagraphStyle(
            "NSICode",
            parent=self.body,
            fontName=mono,
            fontSize=self.size,
            leading=self.size * 1.2,
        )
        self.trace_row = ParagraphStyle(
            "NSITraceRow", parent=self.body, leftIndent=12, spaceAfter=2
        )
        self.credit = ParagraphStyle(
            "NSICredit",
            parent=self.body,
            fontName=self.bold,
            spaceBefore=3 if self.correction else 4,
            spaceAfter=2 if self.correction else 4,
            keepWithNext=True,
        )

    def paragraph(self, text, style=None, *, inline=None):
        if style is None:
            style = self.body
        if inline is None:
            inline = self.print_policy in V36_INLINE_PRINT_POLICIES
        self.story.append(
            Paragraph(
                french_prose_markup(text, inline=inline),
                style,
            )
        )

    def content(self, text, *, paragraph_style=None):
        if paragraph_style is None:
            paragraph_style = self.body
        first_paragraph = True
        for index, (is_code, part) in enumerate(
            _content_parts(text, self.print_policy)
        ):
            if not part.strip():
                continue
            if is_code:
                self.story.append(
                    code_listing(
                        part.strip("\r\n")
                        if self.print_policy in V36_INLINE_PRINT_POLICIES
                        else part.strip("\n"),
                        self.code,
                        self.layout.content_width,
                    )
                )
            else:
                self.paragraph(
                    part.strip(),
                    paragraph_style if first_paragraph else self.body,
                    # Current parser alternates prose/fence/prose, preserving
                    # empty segments. Unsupported fences stay literal prose.
                    inline=self.print_policy in V36_INLINE_PRINT_POLICIES
                    and index % 2 == 0,
                )
                first_paragraph = False

    def network_depth_trace_answer(self, answer: str) -> None:
        marker = (
            "Après le changement, trace de Dijkstra "
            "(sommet fixé et distances provisoires) : "
        )
        introduction, separator, remainder = answer.partition(marker)
        trace, ending, conclusion = remainder.partition(". Le nouveau trajet ")
        rows = trace.split("; ")
        if not separator or not ending or len(rows) != 5:
            raise ValueError("Network depth correction trace is incomplete")
        self.paragraph(introduction + marker)
        for index, row in enumerate(rows):
            self.paragraph(
                row + (";" if index < len(rows) - 1 else "."), self.trace_row
            )
        self.paragraph("Le nouveau trajet " + conclusion)

    def question_content(self, identifier: str, text: str) -> None:
        first_paragraph = True
        for index, (is_code, part) in enumerate(
            _content_parts(text, self.print_policy)
        ):
            if not part.strip():
                continue
            if is_code:
                source = (
                    part.strip("\r\n")
                    if self.print_policy in V36_INLINE_PRINT_POLICIES
                    else part.strip("\n")
                )
                if first_paragraph and self.print_policy in V36_READABLE_PRINT_POLICIES:
                    marker = Paragraph(
                        "&#160;", self.question_style, bulletText=f"{identifier}."
                    )
                    marker.keepWithNext = True
                    self.story.append(marker)
                    first_paragraph = False
                listing = code_listing(source, self.code, self.layout.question_width)
                self.story.append(
                    KeepTogether([listing])
                    if self.large_print and len(source.splitlines()) <= 24
                    else listing
                )
            else:
                value = french_prose_markup(
                    part.strip(),
                    inline=self.print_policy in V36_INLINE_PRINT_POLICIES
                    and index % 2 == 0,
                )
                self.story.append(
                    Paragraph(
                        value,
                        self.question_style,
                        bulletText=f"{identifier}.",
                    )
                    if first_paragraph
                    else Paragraph(value, self.question_followup)
                )
                first_paragraph = False

    @staticmethod
    def point_label(value: str) -> str:
        numeric = value.replace(".", ",")
        return f"{numeric} point" if Decimal(value) <= 1 else f"{numeric} points"

    def _correction_guidance(self) -> None:
        self.paragraph("Consignes générales de correction", self.heading)
        self.paragraph(
            V34_CORRECTION_GUIDANCE
            if self.print_policy in INTERNAL_REVIEW_POLICIES
            else "Barème indicatif : attribuer uniquement les crédits explicitement justifiés. Accepter une méthode équivalente correcte. Ne pas compter deux fois le même élément. Faire vérifier les réponses, variantes et cas limites par un enseignant avant toute utilisation évaluative."
        )
        self.paragraph(
            "Maîtrise de la langue - 2 points sur l'ensemble de la copie", self.heading
        )
        self.paragraph(
            "Apprécier l'orthographe, la syntaxe, la précision du vocabulaire et l'organisation du raisonnement conformément à la grille nationale. La répartition détaillée entre ces dimensions n'est pas présentée comme officielle. Cette application ne note pas les copies des élèves."
        )
        rubric_rows = [["Appréciation globale", "Points indicatifs"]]
        rubric_rows.extend(
            [
                band["label"],
                LANGUAGE_RUBRIC_2027["indicative_points"][band["id"]].replace(".", ","),
            ]
            for band in LANGUAGE_RUBRIC_2027["bands"]
        )
        rubric = Table(
            rubric_rows, colWidths=[self.doc.width * 0.72, self.doc.width * 0.28]
        )
        rubric.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E8E8E8")),
                    ("FONTNAME", (0, 0), (-1, 0), self.bold),
                    ("FONTNAME", (0, 1), (-1, -1), self.regular),
                    ("FONTSIZE", (0, 0), (-1, -1), self.size),
                    ("LEADING", (0, 0), (-1, -1), self.size * 1.2),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 6),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        self.story.extend([Spacer(1, 5), rubric, Spacer(1, 8)])
        self.paragraph(
            "Profil indicatif du logiciel, non barème officiel : retenir une appréciation globale à partir des quatre dimensions officielles (orthographe, syntaxe, lexique et organisation du raisonnement)."
        )

    def _flatten_material(self, question, question_index: int) -> bool:
        kind = question.verification.get("kind")
        if not self.coherent_material_flow:
            return False
        if self.correction and self._separate_source(kind, question_index):
            return False
        return question_index > 0 or (self.correction and kind in WHOLE_CASE_KINDS)

    def _separate_source(self, kind: str | None, question_index: int) -> bool:
        return (self.compact_correction and question_index == 0) or kind in {
            "expression_synthesis_contract",
            "postfix_synthesis_contract",
            "loan_case_contract",
            "curriculum_database_case_contract",
            "round_robin_case_contract",
        }

    def _material_writer(self, exercise: NSIExercise):
        database_case = any(
            question.verification.get("kind")
            in {
                "database_case_contract",
                "loan_case_contract",
                "curriculum_database_case_contract",
                "allocation_case_contract",
            }
            for question in exercise.questions
        )

        def add_material(
            material,
            *,
            show_id=exercise.id != "3"
            and not (self.human_readable_graph_titles and exercise.id == "1"),
            deduplicate_title=database_case,
            balance_columns=database_case,
            flatten=False,
        ):
            material_block = structured_material(
                material,
                body=self.body,
                bold_font=self.bold,
                regular_font=self.regular,
                available_width=self.doc.width,
                balance_columns=balance_columns,
                show_id=show_id
                and material.id not in {"case_states", "tree_nodes", "tree_states"}
                and not (deduplicate_title and material.title == material.id)
                and not (
                    self.coherent_material_flow and material.id.startswith("recon_")
                ),
                modern_graph=self.print_policy in V36_READABLE_PRINT_POLICIES,
                avoid_foreign_graph_edges=self.print_policy
                in V36_FOREIGN_EDGE_PRINT_POLICIES,
                large_print=self.large_print,
                generic_tables=self.print_policy in V36_GENERIC_TABLE_PRINT_POLICIES,
                content_widths=self.print_policy == V36_PRINT_POLICY,
            )
            if flatten:
                # Avoid nested KeepTogether blocks: the outer question group owns
                # pagination, so its measured height must include real children.
                self.story.extend(material_block._content)
            else:
                self.story.append(material_block)

        return add_material

    def _add_exercise(self, exercise_index: int, exercise: NSIExercise) -> None:
        if self.correction or exercise_index:
            self.story.append(PageBreak())
        self.paragraph(
            f"Exercice {exercise.id} ({exercise.target_points.replace('.', ',')} points)",
            self.exercise_heading,
        )
        self.paragraph(exercise_scope_text(exercise.title), self.exercise_scope)
        self.content(exercise.context)
        staged_network_materials = bool(exercise.questions) and all(
            question.verification.get("kind")
            in WHOLE_CASE_KINDS
            | {
                "network_reasoning_contract",
                "network_incident_contract",
                "network_incident_timeline_contract",
                "graph_resilience_contract",
                "graph_route_trace_contract",
                "graph_two_outage_contract",
                "tree_construction_contract",
                "route_selection_contract",
                "route_family_contract",
                "database_audit_contract",
                "database_reconciliation_contract",
            }
            for question in exercise.questions
        )
        staged_material_ids: set[str] = set()
        add_material = self._material_writer(exercise)
        if not staged_network_materials:
            for material in exercise.materials:
                add_material(material)
        final_network_pair_start = None
        security_case_start = None
        for question_index, question in enumerate(exercise.questions):
            material_start = len(self.story)
            if staged_network_materials:
                for material in exercise.materials:
                    if (
                        material.id in question.material_ids
                        and material.id not in staged_material_ids
                    ):
                        add_material(
                            material,
                            flatten=self._flatten_material(question, question_index),
                        )
                        staged_material_ids.add(material.id)
            graph_depth_correction = (
                self.correction
                and question.verification.get("kind") == "graph_tree_depth_contract"
            )
            question_start = len(self.story)
            if (
                not self.correction
                and not self.large_print
                and self.v22_paper
                and question.id == "3i"
                and question.verification.get("kind") == "network_reasoning_contract"
            ):
                security_case_start = material_start
            if (
                not self.correction
                and question.id == "3e"
                and question.verification.get("kind") == "network_depth_contract"
            ):
                final_network_pair_start = question_start
            self.question_content(
                question.id,
                correction_prompt(question.prompt)
                if self.correction and self.compact_correction
                else question.prompt,
            )

            if self.correction:
                self._add_correction(
                    exercise,
                    exercise_index,
                    question,
                    question_index,
                    material_start,
                    question_start,
                    graph_depth_correction,
                )
            else:
                self._group_prompt(
                    question,
                    question_index,
                    material_start,
                    question_start,
                    security_case_start,
                    final_network_pair_start,
                )

    def _group_prompt(
        self,
        question,
        question_index: int,
        material_start: int,
        question_start: int,
        security_case_start: int | None,
        final_network_pair_start: int | None,
    ) -> None:
        if (
            question.id == "3l"
            and security_case_start is not None
            and question.verification.get("kind") == "network_reasoning_contract"
        ):
            self.story[security_case_start:] = [
                KeepTogether(self.story[security_case_start:])
            ]
        if (
            self.coherent_material_flow
            and question_index > 0
            and material_start < question_start
        ):
            self.story[material_start:] = [KeepTogether(self.story[material_start:])]
        elif question.verification.get("kind") in {
            "graph_route_trace_contract",
            "graph_two_outage_contract",
        } and question.id in (
            {"1f", "1g", "1h", "1j"}
            if question.verification.get("kind") == "graph_two_outage_contract"
            else {"1h", "1j"}
        ):
            start = (
                material_start if question.id in {"1f", "1g", "1h"} else question_start
            )
            self.story[start:] = [KeepTogether(self.story[start:])]
        if (
            not self.coherent_material_flow
            or material_start == question_start
            or question_index == 0
        ) and question.verification.get("kind") in WHOLE_CASE_KINDS | {
            "database_audit_contract",
            "database_reconciliation_contract",
        }:
            start = material_start if question.id == "2g" else question_start
            self.story[start:] = [KeepTogether(self.story[start:])]
        if question.verification.get("kind") == "database_depth_contract":
            self.story[question_start:] = [KeepTogether(self.story[question_start:])]
        if (
            question.id == "3f"
            and question.verification.get("kind") == "network_depth_contract"
            and final_network_pair_start is not None
        ):
            self.story[final_network_pair_start:] = [
                KeepTogether(self.story[final_network_pair_start:])
            ]

    def _marking_table(self, question, graph_depth_correction: bool) -> None:
        marking_rows = [
            [
                Paragraph(escape(self.point_label(item.points)), self.body),
                Paragraph(
                    (
                        inline_markup
                        if self.print_policy in V36_INLINE_PRINT_POLICIES
                        else escape
                    )(
                        printable_database_criterion(item.criterion)
                        if question.verification.get("kind")
                        == "database_depth_contract"
                        else item.criterion
                    ),
                    self.body,
                ),
            ]
            for item in question.marking
        ]
        marking_table = Table(
            marking_rows,
            colWidths=[100, self.doc.width - 100]
            if self.large_print
            else [72, self.doc.width - 72],
            hAlign="LEFT",
        )
        marking_table.setStyle(
            TableStyle(
                [
                    (
                        "GRID",
                        (0, 0),
                        (-1, -1),
                        0.35,
                        colors.HexColor("#B8B8B8"),
                    ),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    (
                        "TOPPADDING",
                        (0, 0),
                        (-1, -1),
                        2 if graph_depth_correction else 3,
                    ),
                    (
                        "BOTTOMPADDING",
                        (0, 0),
                        (-1, -1),
                        2 if graph_depth_correction else 3,
                    ),
                ]
            )
        )
        self.story.append(marking_table)

    def _add_correction(
        self,
        exercise: NSIExercise,
        exercise_index: int,
        question,
        question_index: int,
        material_start: int,
        question_start: int,
        graph_depth_correction: bool,
    ) -> None:
        self.story[-1].keepWithNext = True
        answer_start = len(self.story)
        self.paragraph(
            f"Réponse attendue — question {question.id}"
            if question.verification.get("kind")
            in WHOLE_CASE_KINDS
            | {
                "tree_construction_contract",
                "route_selection_contract",
                "route_family_contract",
            }
            else "Réponse attendue",
            self.credit,
        )
        if (
            question.id == "3b"
            and question.verification.get("kind") == "network_depth_contract"
        ):
            self.network_depth_trace_answer(question.answer)
        else:
            self.content(question.answer)
        self.paragraph(f"Barème indicatif — question {question.id}", self.credit)
        self._marking_table(question, graph_depth_correction)
        whole_case_question = question.verification.get("kind") in WHOLE_CASE_KINDS
        if (
            question.verification.get("kind")
            in WHOLE_CASE_KINDS
            | {
                "tree_construction_contract",
                "route_selection_contract",
                "route_family_contract",
            }
            and not whole_case_question
        ):
            # Keep the complete construction, justification and credit
            # together when they fit, without dragging the prompt along.
            self.story[answer_start:] = [KeepTogether(self.story[answer_start:])]
        if self.print_policy in V36_INLINE_PRINT_POLICIES:
            self.story[question_start:] = [
                _QuestionGroup(
                    self.story[question_start:],
                    space_before=0
                    if question_index == 0
                    else (2 if graph_depth_correction else 5),
                )
            ]
        elif whole_case_question:
            # A single flat group keeps a prompt, its answer and credits
            # together when they fit. Nested KeepTogether groups can
            # falsely consume a full page and strand the prompt.
            start = material_start if self.coherent_material_flow else question_start
            if self._separate_source(question.verification.get("kind"), question_index):
                # Source tables must remain available beside the case
                # introduction. Group only the worked question here;
                # including its table can push both onto the next page.
                start = question_start
            self.story[start:] = [KeepTogether(self.story[start:])]
        elif (
            self.coherent_material_flow
            and question_index > 0
            and material_start < question_start
        ):
            self.story[material_start:] = [KeepTogether(self.story[material_start:])]
        elif (
            # The recursive construction owns an answer group above;
            # grouping its prompt too would leave the prior page sparse.
            (
                self.v18_paper
                and question.verification.get("kind")
                not in WHOLE_CASE_KINDS
                | {
                    "tree_construction_contract",
                    "route_selection_contract",
                    "route_family_contract",
                }
            )
            or question.verification.get("kind") == "graph_resilience_contract"
            or question.verification.get("kind") == "network_reasoning_contract"
            or question.verification.get("kind") == "network_incident_contract"
            or question.verification.get("kind") == "network_incident_timeline_contract"
            or question.id == "3f"
            or (
                question.id == "3d"
                and question.verification.get("kind") == "network_depth_contract"
            )
            or (
                question.id in {"1b", "1e", "1f", "1h", "1j"}
                and question.verification.get("kind") == "graph_tree_depth_contract"
            )
        ):
            self.story[question_start:] = [KeepTogether(self.story[question_start:])]
        if self.print_policy not in V36_INLINE_PRINT_POLICIES and (
            question_index < len(exercise.questions) - 1
            or (
                exercise_index < len(self.exercises) - 1 and not self.compact_correction
            )
        ):
            # V34 starts the next exercise with PageBreak. A trailing
            # spacer can spill onto a fresh page and leave it empty.
            self.story.append(Spacer(1, 2 if graph_depth_correction else 5))

    def cover_page(self, canvas, built_doc):
        draw_cover_page(
            canvas,
            built_doc,
            correction=self.correction,
            large_print=self.large_print,
            regular_font=self.regular,
            bold_font=self.bold,
            italic_font=self.italic,
            brand_name=self.brand_name,
            print_policy=self.print_policy,
        )

    def build(self) -> None:
        if self.correction:
            self._correction_guidance()
        for exercise_index, exercise in enumerate(self.exercises):
            self._add_exercise(exercise_index, exercise)
        self.doc.build(
            self.story,
            canvasmaker=partial(
                NumberedCanvas,
                brand_name=self.brand_name,
                print_policy=self.print_policy,
            ),
            onFirstPage=self.cover_page,
        )


def render_assessment(
    path: Path,
    exercises: list[NSIExercise],
    *,
    correction: bool,
    large_print: bool = False,
    human_readable_graph_titles: bool = False,
    coherent_material_flow: bool = False,
    compact_correction: bool = False,
    print_policy: str | None = None,
):
    _AssessmentStory(
        path,
        exercises,
        correction=correction,
        large_print=large_print,
        human_readable_graph_titles=human_readable_graph_titles,
        coherent_material_flow=coherent_material_flow,
        compact_correction=compact_correction,
        print_policy=print_policy,
    ).build()
