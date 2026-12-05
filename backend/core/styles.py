# Professional OpenPyXL Border & Style Helpers
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

EXCEL_NAVY_HEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
EXCEL_WHITE_BOLD_FONT = Font(name="Calibri", size=10, bold=True, color="FFFFFF")

EXCEL_THIN_BORDER = Border(
    left=Side(style='thin', color='CBD5E1'),
    right=Side(style='thin', color='CBD5E1'),
    top=Side(style='thin', color='CBD5E1'),
    bottom=Side(style='thin', color='CBD5E1')
)

EXCEL_HEADER_BORDER = Border(
    left=Side(style='thin', color='94A3B8'),
    right=Side(style='thin', color='94A3B8'),
    top=Side(style='medium', color='1E293B'),
    bottom=Side(style='medium', color='1E293B')
)

EXCEL_TOTAL_ROW_BORDER = Border(
    left=Side(style='thin', color='CBD5E1'),
    right=Side(style='thin', color='CBD5E1'),
    top=Side(style='medium', color='1E293B'),
    bottom=Side(style='double', color='1E293B')
)

EXCEL_CLUSTER_DIVIDER = Border(
    left=Side(style='thin', color='CBD5E1'),
    right=Side(style='medium', color='64748B'),
    top=Side(style='thin', color='CBD5E1'),
    bottom=Side(style='thin', color='CBD5E1')
)

def style_excel_worksheet(ws, header_fill_color="4F46E5"):
    for cell in ws[1]:
        cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color=header_fill_color, end_color=header_fill_color, fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = EXCEL_HEADER_BORDER
        
    if ws.max_row >= 2:
        for row in ws.iter_rows(min_row=2, max_row=ws.max_row, min_col=1, max_col=ws.max_column):
            for cell in row:
                cell.border = EXCEL_THIN_BORDER
                cell.font = Font(name="Calibri", size=10)
                if isinstance(cell.value, (int, float)):
                    cell.alignment = Alignment(horizontal="center", vertical="center")
                else:
                    cell.alignment = Alignment(horizontal="left", vertical="center")
                
    for col in ws.columns:
        max_len = max((len(str(cell.value or '')) for cell in col), default=0)
        col_letter = get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len + 4, 12)

import re
import io
from typing import Optional
from fastapi.responses import StreamingResponse


def rows_to_styled_excel_bytes(
    rows: list,
    columns: Optional[list] = None,
    sheet_name: str = "Sheet1",
    header_fill_color: Optional[str] = "4F46E5",
    footer_text: Optional[str] = None,
    creator: Optional[str] = None,
    title: Optional[str] = None,
    apply_style: bool = True,
) -> bytes:
    """Build a styled single-sheet Excel workbook directly via openpyxl without loading pandas."""
    import openpyxl
    from backend.core.cache import release_process_memory

    wb = openpyxl.Workbook()
    try:
        ws = wb.active
        ws.title = (sheet_name or "Sheet1")[:31]
        if creator:
            wb.properties.creator = creator
            wb.properties.lastModifiedBy = creator
            wb.properties.company = "Doctors For You"
        if title:
            wb.properties.title = title

        cols = list(columns) if columns else (list(rows[0].keys()) if rows and isinstance(rows[0], dict) else [])
        if cols:
            ws.append(cols)
            for row in rows:
                ws.append([row.get(c, "") if isinstance(row, dict) else "" for c in cols])
        elif rows:
            for row in rows:
                ws.append(list(row) if isinstance(row, (list, tuple)) else [row])

        if apply_style and cols:
            style_excel_worksheet(ws, header_fill_color=header_fill_color or "4F46E5")

        if footer_text:
            footer_row = ws.max_row + 2 if (cols or rows) else 1
            f_cell = ws.cell(row=footer_row, column=1, value=footer_text)
            f_cell.font = Font(name="Calibri", size=9, italic=True, color="6B7280")

        output = io.BytesIO()
        wb.save(output)
        return output.getvalue()
    finally:
        try:
            wb.close()
        except Exception:
            pass
        del wb
        release_process_memory()

def safe_filename(district: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]+", "_", district.strip())
    return cleaned.strip("_") or "UNKNOWN"

class ExcelStreamingResponse(StreamingResponse):
    """StreamingResponse subclass that retains body bytes for testability, background streaming, and caching."""
    def __init__(self, content_bytes: bytes, *args, **kwargs):
        self.body = content_bytes
        super().__init__(io.BytesIO(content_bytes), *args, **kwargs)

