"""Loads fictional manufacturing data that matches the documents in sample-data/.

Run from backend/ with: .venv\\Scripts\\python.exe -m app.manufacturing.load_sample_data
Running it again replaces the same rows and does not touch others.
"""

import argparse
import asyncio
from datetime import date

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config.settings import get_settings
from app.models.manufacturing import Incident, Machine, ProductionMonth

HALLS = {"Hall 1": range(1, 8), "Hall 2": range(8, 10), "Hall 3": range(10, 13)}
# number, machine, date, category, cause, downtime hours
INCIDENTS = [
    ("INC-2026-0093", "EL-9", date(2026, 7, 2), "overheating", "blocked coolant filter F-90", 5),
    ("INC-2026-0127", "EL-8", date(2026, 8, 12), "overheating", "clogged coolant filter F-80", 46),
    ("INC-2026-0140", "EL-6", date(2026, 9, 9), "quality", None, None),
]
# month, machine, planned hours, downtime hours, parts produced, parts scrapped, OEE percent
PRODUCTION = [
    (date(2026, 6, 1), "EL-8", 480, 12, 45200, 410, 84.1),
    (date(2026, 6, 1), "EL-9", 480, 9, 46100, 350, 86.0),
    (date(2026, 7, 1), "EL-8", 496, 18, 45900, 520, 82.3),
    (date(2026, 7, 1), "EL-9", 496, 11, 47300, 365, 85.7),
    (date(2026, 8, 1), "EL-8", 480, 61, 38700, 890, 71.5),
    (date(2026, 8, 1), "EL-9", 480, 16, 45400, 340, 85.2),
]


async def load_sample_data(session: AsyncSession, tenant_id: str) -> None:
    for hall, numbers in HALLS.items():
        for number in numbers:
            await session.merge(
                Machine(
                    tenant_id=tenant_id,
                    code=f"EL-{number}",
                    description="Electric injection moulding machine",
                    hall=hall,
                )
            )
    # The other tables refer to the machines.
    await session.flush()
    for incident_number, machine, day, category, cause, downtime in INCIDENTS:
        await session.merge(
            Incident(
                tenant_id=tenant_id,
                number=incident_number,
                machine_code=machine,
                occurred_on=day,
                category=category,
                cause=cause,
                downtime_hours=downtime,
            )
        )
    for month, machine, planned, stopped, produced, scrapped, oee in PRODUCTION:
        await session.merge(
            ProductionMonth(
                tenant_id=tenant_id,
                machine_code=machine,
                month=month,
                planned_hours=planned,
                downtime_hours=stopped,
                parts_produced=produced,
                parts_scrapped=scrapped,
                oee_percent=oee,
            )
        )
    await session.commit()


async def main(tenant_id: str) -> None:
    engine = create_async_engine(get_settings().sqlalchemy_url)
    try:
        async with async_sessionmaker(engine)() as session:
            await load_sample_data(session, tenant_id)
    finally:
        await engine.dispose()
    print(f"Loaded fictional manufacturing data for tenant {tenant_id}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Load fictional manufacturing data.")
    parser.add_argument("--tenant", default=get_settings().default_tenant_id)
    asyncio.run(main(parser.parse_args().tenant))
