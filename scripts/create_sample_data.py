"""Creates the fictional documents in sample-data/.

Run from plantops-ai/ with: backend\\.venv\\Scripts\\python.exe scripts\\create_sample_data.py
"""

from datetime import UTC, datetime
from pathlib import Path

import docx
import openpyxl
from fpdf import FPDF

OUTPUT_FOLDER = Path(__file__).resolve().parents[1] / "sample-data"
NOTICE = "SAMPLE DATA - Fictional document created for testing PlantOps AI."

# Each document is a title and a list of (heading, text) pairs.
Section = tuple[str, str]

EL8_MAINTENANCE: list[Section] = [
    (
        "Machine details",
        "Machine: EL-8, electric injection moulding machine, Hall 2.\n"
        "Report number: MR-2026-0814. Date: 14 August 2026. Technician: A. Sample.\n"
        "Reason for the visit: machine EL-8 stopped with a high temperature alarm on "
        "12 August 2026.",
    ),
    (
        "Findings",
        "EL-8 overheated because the flow of coolant was too low. The coolant filter F-80 was "
        "clogged with metal particles and scale. The flow was 11 litres per minute, while the "
        "specified minimum is 25 litres per minute.\n"
        "The impeller of coolant pump P-802 was also worn, which reduced the flow further.\n"
        "The hydraulic oil temperature reached 78 degrees Celsius. The alarm limit is 65 degrees "
        "Celsius. The temperature sensor was tested and works correctly.",
    ),
    (
        "Root cause",
        "The filter change planned for June 2026 was not carried out. The filter had been in use "
        "for 2,900 operating hours, although it must be replaced every 1,500 operating hours.",
    ),
    (
        "Work carried out",
        "1. Replaced coolant filter F-80.\n"
        "2. Replaced the impeller of coolant pump P-802.\n"
        "3. Flushed the cooling circuit and refilled it with new coolant.\n"
        "4. Test run of 4 hours: flow 29 litres per minute, oil temperature stable at 52 degrees "
        "Celsius.",
    ),
    (
        "Recommendations",
        "Check the coolant flow of EL-8 every week until the end of October 2026. Add an "
        "automatic reminder for the filter change to the maintenance schedule.",
    ),
]

EL9_MAINTENANCE: list[Section] = [
    (
        "Machine details",
        "Machine: EL-9, electric injection moulding machine, Hall 2. Report number: "
        "MR-2026-0821. Date: 21 August 2026. Technician: B. Example. Reason for the visit: "
        "planned maintenance after 6,000 operating hours.",
    ),
    (
        "Findings",
        "EL-9 is in good condition. The coolant flow is 30 litres per minute and the oil "
        "temperature is 49 degrees Celsius. The drive belt of the ejector shows cracks. The "
        "noise reported by the operators came from a dry bearing on the clamping unit.",
    ),
    (
        "Work carried out",
        "Replaced the ejector drive belt. Lubricated the bearings of the clamping unit. "
        "Replaced the coolant filter as planned.",
    ),
    (
        "Recommendations",
        "Inspect the clamping unit bearings again after 500 operating hours. The next planned "
        "maintenance is due in February 2027.",
    ),
]

COOLING_SOP: list[Section] = [
    (
        "Purpose and scope",
        "This procedure describes how to inspect and maintain the cooling systems of the "
        "injection moulding machines EL-1 to EL-12. Document number: SOP-COOL-004, version 3.",
    ),
    (
        "Safety",
        "- Stop the machine and lock it out before opening the cooling circuit.\n"
        "- Wait until the coolant is below 40 degrees Celsius.\n"
        "- Wear safety glasses and chemical-resistant gloves.",
    ),
    (
        "Operating limits",
        "- Coolant flow: at least 25 litres per minute.\n"
        "- Hydraulic oil temperature: normal range 45 to 55 degrees Celsius.\n"
        "- Warning at 60 degrees Celsius, alarm and automatic stop at 65 degrees Celsius.",
    ),
    (
        "Maintenance intervals",
        "- Every week: check the coolant level and look for leaks.\n"
        "- Every month: measure and record the coolant flow.\n"
        "- Every 1,500 operating hours: replace the coolant filter.\n"
        "- Every 12 months: replace the coolant and flush the circuit.",
    ),
    (
        "Response to a high temperature alarm",
        "1. Leave the machine stopped. Do not reset the alarm.\n"
        "2. Check the coolant level and look for leaks.\n"
        "3. Measure the coolant flow. If it is below 25 litres per minute, inspect the filter "
        "first and then the pump.\n"
        "4. Inform the maintenance team and write an incident report.\n"
        "5. Restart only after the maintenance team has released the machine.",
    ),
]

OVERHEATING_INCIDENT: list[Section] = [
    (
        "Summary",
        "Incident number: INC-2026-0127. Machine: EL-8, Hall 2. Date: 12 August 2026, 14:20. "
        "Reported by: shift supervisor C. Specimen. Nobody was injured.",
    ),
    (
        "Sequence of events",
        "13:35 - The operator noticed a temperature warning of 60 degrees Celsius on EL-8 and "
        "continued production.\n"
        "14:05 - The oil temperature rose to 71 degrees Celsius. The alarm sounded, but the "
        "automatic stop did not react.\n"
        "14:20 - The operator pressed the emergency stop at 78 degrees Celsius.\n"
        "14:30 - The maintenance team locked out the machine.",
    ),
    (
        "Consequences",
        "EL-8 was out of service for 46 hours. 310 parts were scrapped. Order 55-1093 was "
        "delivered two days late.",
    ),
    (
        "Contributing factors",
        "The cause of the overheating was the clogged coolant filter F-80. "
        "The operator had not been trained to respond to temperature warnings. The automatic "
        "stop had been disabled during a software update in July 2026 and was not enabled again.",
    ),
    (
        "Corrective actions",
        "1. Enable the automatic stop on EL-8 and check it on all machines. Done on 13 August "
        "2026.\n"
        "2. Train all operators in Hall 2 on SOP-COOL-004. Due on 30 September 2026.\n"
        "3. Test the automatic stop after every software update.",
    ),
]

# No single one of the next three documents says which machines share the faulty component.
TEXT_DOCUMENTS = {
    "Incident INC-2026-0093.txt": (
        "Incident report INC-2026-0093. Machine: EL-9, Hall 2. Date: 2 July 2026, 11:05.\n\n"
        "The machine stopped with a high temperature alarm at 65 degrees Celsius. The coolant "
        "filter F-90 was blocked with fibres, so the coolant flow was too low.\n\n"
        "Consequences: 5 hours out of service. The filter was replaced. Nobody was injured."
    ),
    "Incident INC-2026-0140.txt": (
        "Incident report INC-2026-0140. Machine: EL-6, Hall 1. Date: 9 September 2026, 03:30."
        "\n\nThe surface of the parts became dull and the mould temperature varied by 12 degrees. "
        "The night shift stopped production after 85 rejected parts. The cause was unknown when "
        "this report was written."
    ),
    "Maintenance record MR-2026-0911.txt": (
        "Maintenance record MR-2026-0911 for INC-2026-0140. Date: 11 September 2026.\n\n"
        "The thermostatic valve TV-20 was stuck in a half open position and could not be "
        "repaired. A new valve was fitted and calibrated.\n\nCarried out by D. Muster in 2 hours."
    ),
    "Component register.txt": (
        "Component register, Halls 1 to 3. Status: 1 October 2026.\n\n"
        "TV-20: fitted to EL-6, EL-10 and EL-12.\n"
        "TV-31: fitted to EL-3 and EL-4.\n"
        "HX-7: fitted to EL-1, EL-2 and EL-5."
    ),
}

PRODUCTION_HEADER = [
    "Month",
    "Machine",
    "Planned hours",
    "Downtime hours",
    "Parts produced",
    "Parts scrapped",
    "OEE percent",
]
PRODUCTION_ROWS: list[list[str | int | float]] = [
    ["June 2026", "EL-8", 480, 12, 45200, 410, 84.1],
    ["June 2026", "EL-9", 480, 9, 46100, 350, 86.0],
    ["July 2026", "EL-8", 496, 18, 45900, 520, 82.3],
    ["July 2026", "EL-9", 496, 11, 47300, 365, 85.7],
    ["August 2026", "EL-8", 480, 61, 38700, 890, 71.5],
    ["August 2026", "EL-9", 480, 16, 45400, 340, 85.2],
]
DOWNTIME_HEADER = ["Month", "Machine", "Reason", "Hours"]
DOWNTIME_ROWS: list[list[str | int | float]] = [
    ["August 2026", "EL-8", "Overheating, incident INC-2026-0127", 46],
    ["August 2026", "EL-8", "Tool changes", 15],
    ["August 2026", "EL-9", "Planned maintenance", 8],
    ["August 2026", "EL-9", "Tool changes", 8],
]


def write_pdf(path: Path, title: str, sections: list[Section]) -> None:
    pdf = FPDF()
    pdf.set_title(f"{title} (sample data)")
    pdf.set_creation_date(datetime(2026, 9, 1, tzinfo=UTC))
    pdf.add_page()

    def write(text: str, *, size: int, bold: bool = False) -> None:
        pdf.set_font("helvetica", style="B" if bold else "", size=size)
        pdf.multi_cell(0, size * 0.55, text, new_x="LMARGIN", new_y="NEXT")

    write(NOTICE, size=9)
    pdf.ln(4)
    write(title, size=17, bold=True)
    for heading, text in sections:
        pdf.ln(4)
        write(heading, size=13, bold=True)
        write(text, size=11)
    pdf.output(str(path))


def write_docx(path: Path, title: str, sections: list[Section]) -> None:
    document = docx.Document()
    document.core_properties.title = f"{title} (sample data)"
    document.core_properties.author = "PlantOps AI sample data"
    document.add_paragraph(NOTICE)
    document.add_heading(title, level=0)
    for heading, text in sections:
        document.add_heading(heading, level=1)
        document.add_paragraph(text)
    document.save(str(path))


def write_markdown(path: Path, title: str, sections: list[Section]) -> None:
    parts = [f"> {NOTICE}", f"# {title}"]
    parts += [f"## {heading}\n\n{text}" for heading, text in sections]
    path.write_text("\n\n".join(parts) + "\n", encoding="utf-8", newline="\n")


def write_xlsx(path: Path) -> None:
    workbook = openpyxl.Workbook()
    workbook.properties.title = "Production performance report (sample data)"
    workbook.properties.creator = "PlantOps AI sample data"
    tables = {
        "Performance": [PRODUCTION_HEADER, *PRODUCTION_ROWS],
        "Downtime": [DOWNTIME_HEADER, *DOWNTIME_ROWS],
    }
    workbook.remove(workbook.worksheets[0])
    for name, rows in tables.items():
        sheet = workbook.create_sheet(name)
        for row in rows:
            sheet.append(row)
    workbook.create_sheet("About").append([NOTICE])
    workbook.save(path)


def main() -> None:
    OUTPUT_FOLDER.mkdir(exist_ok=True)
    write_pdf(
        OUTPUT_FOLDER / "EL-8 maintenance report.pdf", "Maintenance report EL-8", EL8_MAINTENANCE
    )
    write_docx(
        OUTPUT_FOLDER / "EL-9 maintenance report.docx", "Maintenance report EL-9", EL9_MAINTENANCE
    )
    write_markdown(OUTPUT_FOLDER / "Cooling system SOP.md", "Cooling system SOP", COOLING_SOP)
    write_pdf(
        OUTPUT_FOLDER / "Machine overheating incident report.pdf",
        "Machine overheating incident report",
        OVERHEATING_INCIDENT,
    )
    write_xlsx(OUTPUT_FOLDER / "Production performance report.xlsx")
    for name, text in TEXT_DOCUMENTS.items():
        content = f"{NOTICE}\n\n{text}\n"
        (OUTPUT_FOLDER / name).write_text(content, encoding="utf-8", newline="\n")
    print(f"Created {5 + len(TEXT_DOCUMENTS)} sample documents in {OUTPUT_FOLDER}")


if __name__ == "__main__":
    main()
