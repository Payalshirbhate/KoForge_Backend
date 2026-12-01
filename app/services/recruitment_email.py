from app.config import settings
from app.models.application import APPLICATION_STATUS_LABELS
from app.services.email_service import send_email


def send_application_confirmation(
    candidate_name: str,
    email: str,
    job_title: str,
    tracking_id: str,
) -> bool:
    subject = "Application Received - KoForge Careers"
    body = f"""Hello {candidate_name},

Thank you for applying for the position of {job_title} at KoForge.

Your application has been submitted successfully.

Tracking ID: {tracking_id}
Current Status: Applied

You can track your application using your Tracking ID and registered email address on the KoForge Careers page.

Regards,
KoForge Recruitment Team
"""
    return send_email(email, subject, body)


def send_hr_new_application_alert(
    candidate_name: str,
    email: str,
    phone: str,
    job_title: str,
    tracking_id: str,
    total_experience: float | None,
) -> bool:
    receiver = settings.CAREERS_RECEIVER_EMAIL
    if not receiver:
        return False

    exp_display = (
        f"{total_experience} years"
        if total_experience is not None
        else "Not specified"
    )
    subject = f"New Job Application - {job_title} ({tracking_id}) | KoForge"
    body = f"""Dear KoForge HR Team,

A new candidate application has been received.

Tracking ID: {tracking_id}
Position: {job_title}
Candidate: {candidate_name}
Email: {email}
Phone: {phone}
Total Experience: {exp_display}

Please log in to the KoForge HR Workspace to review the resume and update status.

Regards,
KoForge Notification System
"""
    return send_email(str(receiver), subject, body)


def send_status_update_email(
    candidate_name: str,
    email: str,
    job_title: str,
    tracking_id: str,
    status_value: str,
) -> bool:
    subject = "Application Status Updated - KoForge Careers"
    status_label = APPLICATION_STATUS_LABELS.get(
        status_value,
        status_value.replace("_", " ").title(),
    )
    body = f"""Hello {candidate_name},

There is an update regarding your application for the position of {job_title} at KoForge.

Tracking ID: {tracking_id}
Current Status: {status_label}

You can track your application using your Tracking ID and registered email address on the KoForge Careers page.

Regards,
KoForge Recruitment Team
"""
    return send_email(email, subject, body)
