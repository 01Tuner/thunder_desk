import re
from pathlib import Path
from urllib.parse import quote, unquote

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint, escape_html
from jinja2 import Environment, FileSystemLoader
from markupsafe import Markup, escape

DOCTYPE = "Letter Head Designer"
DEFAULT_PRIMARY = "#1b365d"
DEFAULT_ACCENT = "#2563eb"
TEMPLATE_STYLES = {
    "Diagonal Ribbon": "ribbon",
    "Split Minimal": "minimal",
    "Bilingual Classic": "classic",
    "Top Accent Bar": "accent-bar",
    "Geometric Corner": "geometric",
    "Framed Executive": "framed",
    "Side Accent Strip": "side-strip",
    "Dark Executive": "dark",
    "Double Rule": "double-rule",
    "Centered Crest": "centered-crest",
    "Split Banner": "split-banner",
    "Offset Frame": "offset-frame",
    "Tally Style": "tally",
}
TEXT_FIELDS = (
    "company_name_en",
    "company_name_ar",
    "tagline",
    "company_address",
    "vat_number",
    "cr_number",
    "phone",
    "email",
    "website",
)
TEMPLATES = Environment(loader=FileSystemLoader(Path(__file__).parent), autoescape=True)


class LetterHeadDesigner(Document):
    def before_save(self):
        header, footer = render_letter_head(self)

        if self.selected_letter_head:
            letter_head = frappe.get_doc("Letter Head", self.selected_letter_head, for_update=True)
        else:
            design_name = self.name
            if frappe.db.exists("Letter Head", design_name):
                frappe.throw(
                    _(
                        "A Letter Head named {0} already exists. "
                        "Select it in the Letter Head field or use a different Design Name."
                    ).format(frappe.bold(escape_html(design_name)))
                )
            letter_head = frappe.new_doc("Letter Head")
            letter_head.letter_head_name = design_name
            letter_head.flags.thunder_designer_html = True

        letter_head.update(
            {"source": "HTML", "footer_source": "HTML", "content": header, "footer": footer}
        )
        letter_head.save()
        self.selected_letter_head = letter_head.name


def keep_designer_header_in_html(letter_head, method=None):
    # The native before_insert defaults new Letter Heads to the Image editor.
    if letter_head.flags.thunder_designer_html:
        letter_head.source = "HTML"


@frappe.whitelist()
def get_preview(design):
    frappe.has_permission(DOCTYPE, ptype="read", throw=True)
    design = frappe.parse_json(design)
    if not isinstance(design, dict):
        frappe.throw(_("A letterhead design is required to preview."))
    header, footer = render_letter_head(design)
    return TEMPLATES.get_template("preview.html").render(header=header, footer=footer)


@frappe.whitelist()
def get_template_gallery():
    frappe.has_permission(DOCTYPE, ptype="read", throw=True)
    appearance = {"primary": DEFAULT_PRIMARY, "accent": DEFAULT_ACCENT, "logo_size": 62}
    sample = {
        **appearance,
        "company_name_en": _("Company Name"),
        "company_name_ar": "اسم الشركة",
        "company_address": _("Company Address"),
        "phone": "+966 12 345 6789",
        "vat_number": "123456789",
    }
    template = TEMPLATES.get_template("letter_head.html")
    previews = []
    for name, style in TEMPLATE_STYLES.items():
        layout = template.make_module({**sample, "style": style})
        previews.append({"name": name, "header": layout.header(False), "footer": layout.footer()})
    return {"css": TEMPLATES.get_template("letter_head.css").render(appearance), "previews": previews}


def render_letter_head(design):
    style = TEMPLATE_STYLES.get(design.get("template_style") or "Diagonal Ribbon")
    if not style:
        frappe.throw(_("Select a Letter Head template."))

    logo = get_logo_url(design.get("logo"))
    values = {field: escape_letter_head_text(design.get(field)) for field in TEXT_FIELDS}
    template = TEMPLATES.get_template("letter_head.html").make_module(
        {
            **values,
            "style": style,
            "logo": logo,
            "logo_size": bounded_int(design.get("logo_size"), 62, 36, 120, _("Logo Size")),
            "primary": get_color(design.get("primary_color"), DEFAULT_PRIMARY, _("Primary Color")),
            "accent": get_color(design.get("accent_color"), DEFAULT_ACCENT, _("Accent Color")),
            "watermark_opacity": (
                bounded_int(design.get("watermark_opacity"), 7, 3, 20, _("Watermark Opacity")) / 100
                if logo and cint(design.get("show_watermark"))
                else 0
            ),
        }
    )
    return template.header(), template.footer()


def escape_letter_head_text(value):
    # Frappe renders saved Letter Head HTML as Jinja when printing.
    text = str(escape(str(value or "").strip()))
    return Markup(text.replace("{", "&#123;").replace("}", "&#125;"))


def get_color(value, default, label):
    value = value or default
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", value):
        frappe.throw(_("{0} must be a six-digit hex color.").format(label))
    return value


def bounded_int(value, default, minimum, maximum, label):
    result = default if value is None or value == "" else cint(value)
    if not minimum <= result <= maximum:
        frappe.throw(_("{0} must be between {1} and {2}.").format(label, minimum, maximum))
    return result


def get_logo_url(value):
    if not value:
        return ""

    path = unquote(value)
    if not re.fullmatch(r"/files/[^/\\\x00-\x1f]+\.(?:png|jpe?g|gif|webp|svg)", path, re.I):
        frappe.throw(_("Upload a public PNG, JPEG, GIF, WebP, or SVG file for the logo."))

    if not frappe.db.exists("File", {"file_url": ("in", [value, path]), "is_private": 0}):
        frappe.throw(_("The logo must be an existing public file."))

    return quote(path, safe="/")
