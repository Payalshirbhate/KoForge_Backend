"""
Seed fresh HR administrator credentials and KoForge sample job vacancies.

Usage:
  python scripts/seed_koforge_careers.py --username koforge_hr --email careers@koforge.example.com --password <PASSWORD>

Or via environment variables:
  SEED_HR_USERNAME, SEED_HR_EMAIL, SEED_HR_PASSWORD
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path
import sys

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.database import SessionLocal
from app.models.job import Job, JobStatus
from app.models.user import HRProfile, User
from app.services.auth_service import hash_password, validate_password_strength


SAMPLE_VACANCIES = [
    {
        "job_code": "KF-ENG-101",
        "title": "Mechanical Design Engineer (Conveyors)",
        "department": "Engineering",
        "location": "Pune, Maharashtra",
        "employment_type": "Full-time",
        "experience_level": "2-5 yrs",
        "key_skills": "SolidWorks, belt/roller design, GD&T",
        "description": (
            "Design industrial belt, roller, and chain conveyor assemblies tailored to "
            "manufacturing, warehousing, and heavy-industry plant layouts."
        ),
        "requirements": (
            "B.E./B.Tech in Mechanical Engineering with 2-5 years of experience in "
            "conveyor CAD modeling (SolidWorks), GD&T, and structural load calculations."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-ENG-102",
        "title": "Automation Engineer (PLC/SCADA)",
        "department": "Engineering",
        "location": "Pune, Maharashtra",
        "employment_type": "Full-time",
        "experience_level": "3-6 yrs",
        "key_skills": "Siemens/Allen-Bradley PLC, SCADA, VFD",
        "description": (
            "Develop PLC logic, VFD drive configurations, safety interlocks, and SCADA/HMI "
            "screens for high-throughput industrial conveyor lines."
        ),
        "requirements": (
            "3-6 years hands-on experience with Siemens TIA Portal / Allen-Bradley Studio 5000, "
            "VFD commissioning, industrial safety circuits, and SCADA visualization."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-ENG-103",
        "title": "Commissioning Engineer",
        "department": "Engineering",
        "location": "Pan-India (travel)",
        "employment_type": "Full-time",
        "experience_level": "2-4 yrs",
        "key_skills": "Site commissioning, electrical panels, safety",
        "description": (
            "Lead on-site mechanical alignment, control panel testing, sensor calibration, "
            "and customer acceptance trials across India and client plants."
        ),
        "requirements": (
            "2-4 years in industrial automation/conveyor site commissioning, electrical panel "
            "troubleshooting, and willingness to travel across client plant locations."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-SW-201",
        "title": "Full-Stack Developer",
        "department": "Software & Technology",
        "location": "Pune / Hybrid",
        "employment_type": "Full-time",
        "experience_level": "2-5 yrs",
        "key_skills": "React, Python/Node.js, PostgreSQL, REST",
        "description": (
            "Build real-time dashboards, alarm workflows, and operational reporting modules "
            "for the KoForge Conveyor Management System (CMS)."
        ),
        "requirements": (
            "2-5 years building production React applications and REST APIs (FastAPI/Node.js) "
            "backed by PostgreSQL."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-SW-202",
        "title": "IoT / Embedded Engineer",
        "department": "Software & Technology",
        "location": "Pune, Maharashtra",
        "employment_type": "Full-time",
        "experience_level": "2-5 yrs",
        "key_skills": "MQTT, ESP32/STM32, Modbus, C/C++",
        "description": (
            "Design edge telemetry firmware and industrial gateway connectors for vibration, "
            "temperature, motor load, and belt speed sensors."
        ),
        "requirements": (
            "2-5 years in embedded C/C++ on ESP32/STM32, Modbus RTU/TCP, OPC-UA, and MQTT "
            "telemetry pipelines."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-SW-203",
        "title": "Data Analyst (Predictive Maintenance)",
        "department": "Software & Technology",
        "location": "Remote / Hybrid",
        "employment_type": "Full-time",
        "experience_level": "1-4 yrs",
        "key_skills": "Python, SQL, time-series, ML basics",
        "description": (
            "Analyze high-frequency conveyor sensor streams to detect bearing wear, motor "
            "overloads, and maintenance anomalies before unplanned stoppages occur."
        ),
        "requirements": (
            "1-4 years working with Python, SQL, time-series anomaly detection, and "
            "industrial telemetry visualization."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-SW-204",
        "title": "QA Automation Engineer",
        "department": "Software & Technology",
        "location": "Pune / Hybrid",
        "employment_type": "Full-time",
        "experience_level": "2-4 yrs",
        "key_skills": "Selenium/Playwright, API testing, CI",
        "description": (
            "Own end-to-end automated regression suites covering KoForge CMS web interfaces, "
            "REST APIs, and alert workflows."
        ),
        "requirements": (
            "2-4 years in test automation with Playwright or Selenium, pytest/API testing, "
            "and CI pipeline integration."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-BIZ-301",
        "title": "Technical Sales Executive",
        "department": "Sales & Marketing",
        "location": "Mumbai / Pune",
        "employment_type": "Full-time",
        "experience_level": "3-6 yrs",
        "key_skills": "B2B industrial sales, proposals",
        "description": (
            "Partner with plant heads and operations leaders to scope conveyor automation, "
            "retrofits, and CMS deployments across manufacturing and logistics."
        ),
        "requirements": (
            "3-6 years in B2B industrial automation or material-handling technical sales, "
            "proposal scoping, and consultative client discovery."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-INT-401",
        "title": "Software Engineering Intern",
        "department": "Internship",
        "location": "Pune / Hybrid",
        "employment_type": "6-month internship",
        "experience_level": "Fresher",
        "key_skills": "JavaScript/Python basics, eager to learn",
        "description": (
            "Work alongside KoForge software engineers on UI components, API endpoints, "
            "and internal monitoring tools."
        ),
        "requirements": (
            "Final-year CS/IT student or recent graduate with strong fundamentals in "
            "JavaScript, Python, Git, and SQL."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-INT-402",
        "title": "Mechanical Engineering Intern",
        "department": "Internship",
        "location": "Pune, Maharashtra",
        "employment_type": "6-month internship",
        "experience_level": "Fresher",
        "key_skills": "CAD basics, mechanical fundamentals",
        "description": (
            "Assist mechanical design engineers with 3D conveyor sub-assemblies, BOMs, "
            "and fabrication drawings."
        ),
        "requirements": (
            "Final-year Mechanical Engineering student or fresher familiar with SolidWorks/AutoCAD "
            "and machine design fundamentals."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
    {
        "job_code": "KF-INT-403",
        "title": "Automation Intern",
        "department": "Internship",
        "location": "Pune, Maharashtra",
        "employment_type": "3-month internship",
        "experience_level": "Fresher",
        "key_skills": "Electrical/Instrumentation background",
        "description": (
            "Support PLC panel wiring verification, sensor bench testing, and HMI screen "
            "documentation in our Pune engineering lab."
        ),
        "requirements": (
            "Electrical, Electronics, or Instrumentation student/fresher interested in "
            "industrial PLC/SCADA automation."
        ),
        "status": JobStatus.PUBLISHED.value,
    },
]


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed fresh KoForge HR user and sample jobs.")
    parser.add_argument("--username", default=os.getenv("SEED_HR_USERNAME", "koforge_hr"))
    parser.add_argument("--email", default=os.getenv("SEED_HR_EMAIL", "careers@koforge.example.com"))
    parser.add_argument("--first-name", default=os.getenv("SEED_HR_FIRST_NAME", "KoForge"))
    parser.add_argument("--last-name", default=os.getenv("SEED_HR_LAST_NAME", "HR Admin"))
    parser.add_argument("--password", default=os.getenv("SEED_HR_PASSWORD"))
    parser.add_argument("--reset-password", action="store_true")
    args = parser.parse_args()

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == args.username).first()
        if user is None:
            if not args.password:
                print("Error: --password or SEED_HR_PASSWORD is required when creating a new HR user.", file=sys.stderr)
                return 1
            errors = validate_password_strength(args.password)
            if errors:
                print("Password validation failed:", "; ".join(errors), file=sys.stderr)
                return 1
            user = User(
                username=args.username,
                email=args.email,
                first_name=args.first_name,
                last_name=args.last_name,
                password_hash=hash_password(args.password),
                is_staff=True,
                is_superuser=True,
                is_active=True,
            )
            db.add(user)
            db.flush()
            db.add(HRProfile(user_id=user.id))
            print(f"Created fresh HR admin user: {user.username}")
        else:
            if args.reset_password:
                if not args.password:
                    print("Error: --password or SEED_HR_PASSWORD required with --reset-password.", file=sys.stderr)
                    return 1
                errors = validate_password_strength(args.password, user=user)
                if errors:
                    print("Password validation failed:", "; ".join(errors), file=sys.stderr)
                    return 1
                user.password_hash = hash_password(args.password)
                print(f"Updated password for HR user: {user.username}")
            else:
                print(f"HR user already exists: {user.username}")

        created_jobs = 0
        for item in SAMPLE_VACANCIES:
            exists = db.query(Job).filter(Job.job_code == item["job_code"]).first()
            if not exists:
                db.add(Job(**item, created_by_id=user.id))
                created_jobs += 1

        db.commit()
        total_jobs = db.query(Job).count()
        print(f"Seeded {created_jobs} new sample vacancies (total jobs in DB: {total_jobs}).")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
