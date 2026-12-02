from datetime import datetime

from typing import Optional
 
from fastapi import FastAPI, HTTPException, Header

from fastapi.middleware.cors import CORSMiddleware

from pydantic import BaseModel
 
import firebase_admin

from firebase_admin import auth, firestore
 
 
# ============================================================

# FIREBASE SETUP

# ============================================================
 
if not firebase_admin._apps:

    firebase_admin.initialize_app()
 
db = firestore.client()
 
 
# ============================================================

# FASTAPI SETUP

# ============================================================
 
app = FastAPI(title="Appointment Booking API")
 
 
app.add_middleware(

    CORSMiddleware,

    allow_origins=[

        "http://localhost:3000",

        "http://127.0.0.1:3000",

    ],

    allow_credentials=True,

    allow_methods=["*"],

    allow_headers=["*"],

)
 
 
# ============================================================

# CONSTANTS

# ============================================================
 
APPOINTMENT_STATUSES = [

    "Pending",

    "Confirmed",

    "Completed",

    "Cancelled by client",

    "Cancelled by accountant",

    "Rescheduled",

    "No-show",

]
 
 
INACTIVE_STATUSES = {

    "Cancelled by client",

    "Cancelled by accountant",

    "Rescheduled",

}
 
 
# These match the services currently in your frontend

SERVICE_RULES = {

    "tax-preparation": {

        "duration": 60,

        "buffer": 15,

    },
 
    "bookkeeping": {

        "duration": 60,

        "buffer": 15,

    },
 
    "accounting-consultation": {

        "duration": 30,

        "buffer": 0,

    },
 
    "business-tax": {

        "duration": 90,

        "buffer": 15,

    },
 
    "gst-filing": {

        "duration": 30,

        "buffer": 0,

    },

}
 
 
# ============================================================

# PYDANTIC MODELS

# ============================================================
 
class AppointmentCreate(BaseModel):

    serviceId: str

    date: str

    time: str
 
    clientName: str

    clientEmail: str

    clientPhone: Optional[str] = None
 
    notes: str = ""
 
    # Used when rescheduling an existing appointment

    replaceId: Optional[str] = None
 
 
class AppointmentStatusUpdate(BaseModel):

    status: str
 
 
class BlockedTimeCreate(BaseModel):

    date: str

    start: str

    end: str

    reason: str
 
 
class ProfileInput(BaseModel):

    firstName: str

    lastName: str

    email: str

    phone: str
 
 
# ============================================================

# HELPER FUNCTIONS

# ============================================================
 
def current_time():

    return datetime.utcnow().isoformat()
 
 
def time_to_minutes(time_string: str):

    """

    Converts:

        09:30 -> 570

        14:00 -> 840

    """
 
    try:

        hour, minute = time_string.split(":")
 
        return int(hour) * 60 + int(minute)
 
    except Exception:

        raise HTTPException(

            status_code=400,

            detail="Invalid time format. Use HH:MM."

        )
 
 
def get_optional_user(authorization: Optional[str]):

    """

    Reads Firebase ID token from:
 
        Authorization: Bearer TOKEN
 
    Returns None if user is not logged in.

    """
 
    if not authorization:

        return None
 
    if not authorization.startswith("Bearer "):

        raise HTTPException(

            status_code=401,

            detail="Invalid authorization header."

        )
 
    token = authorization.replace("Bearer ", "", 1)
 
    try:

        return auth.verify_id_token(token)
 
    except Exception:

        raise HTTPException(

            status_code=401,

            detail="Invalid or expired login session."

        )
 
 
def require_user(authorization: Optional[str]):

    user = get_optional_user(authorization)
 
    if user is None:

        raise HTTPException(

            status_code=401,

            detail="You must be signed in."

        )
 
    return user
 
 
def require_admin(authorization: Optional[str]):

    """

    Checks Firebase Auth and then checks the user's

    Firestore profile for:
 
        role: "admin"

    """
 
    user = require_user(authorization)
 
    uid = user["uid"]
 
    user_document = (

        db.collection("users")

        .document(uid)

        .get()

    )
 
    if not user_document.exists:

        raise HTTPException(

            status_code=403,

            detail="Admin access required."

        )
 
    user_data = user_document.to_dict()
 
    if user_data.get("role") != "admin":

        raise HTTPException(

            status_code=403,

            detail="Admin access required."

        )
 
    return user
 
 
def write_audit(actor: str, action: str):

    """

    Creates an audit/activity log entry.

    """
 
    audit_ref = db.collection("auditLog").document()
 
    audit_ref.set({

        "id": audit_ref.id,

        "at": current_time(),

        "actor": actor,

        "action": action,

    })
 
 
def appointment_conflicts(

    service_id: str,

    date: str,

    time: str,

    ignore_id: Optional[str] = None,

):

    """

    Prevents two appointments from overlapping.
 
    Also checks accountant blocked-time entries.

    """
 
    if service_id not in SERVICE_RULES:

        raise HTTPException(

            status_code=400,

            detail="Unknown service."

        )
 
    service = SERVICE_RULES[service_id]
 
    requested_start = time_to_minutes(time)
 
    requested_end = (

        requested_start

        + service["duration"]

        + service["buffer"]

    )
 
    # --------------------------------------------------------

    # CHECK EXISTING APPOINTMENTS

    # --------------------------------------------------------
 
    appointments = (

        db.collection("appointments")

        .where("date", "==", date)

        .stream()

    )
 
    for document in appointments:
 
        if document.id == ignore_id:

            continue
 
        appointment = document.to_dict()
 
        if appointment.get("status") in INACTIVE_STATUSES:

            continue
 
        existing_service_id = appointment.get("serviceId")
 
        existing_service = SERVICE_RULES.get(

            existing_service_id,

            {

                "duration": 60,

                "buffer": 0,

            }

        )
 
        existing_start = time_to_minutes(

            appointment["time"]

        )
 
        existing_end = (

            existing_start

            + existing_service["duration"]

            + existing_service["buffer"]

        )
 
        # Overlap check

        if (

            requested_start < existing_end

            and requested_end > existing_start

        ):

            return True
 
    # --------------------------------------------------------

    # CHECK BLOCKED TIMES

    # --------------------------------------------------------
 
    blocked_times = (

        db.collection("blockedTimes")

        .where("date", "==", date)

        .stream()

    )
 
    for document in blocked_times:
 
        block = document.to_dict()
 
        blocked_start = time_to_minutes(

            block["start"]

        )
 
        blocked_end = time_to_minutes(

            block["end"]

        )
 
        if (

            requested_start < blocked_end

            and requested_end > blocked_start

        ):

            return True
 
    return False
 
 
# ============================================================

# BASIC TEST ROUTE

# ============================================================
 
@app.get("/health")

def health():

    return {

        "success": True,

        "message": "Backend is running."

    }
 
 
# ============================================================

# CLIENT - CREATE APPOINTMENT

# ============================================================
 
@app.post("/appointments")

def create_appointment(

    appointment: AppointmentCreate,

    authorization: Optional[str] = Header(default=None),

):
 
    logged_in_user = get_optional_user(

        authorization

    )
 
    # --------------------------------------------------------

    # VALIDATION

    # --------------------------------------------------------
 
    if appointment.serviceId not in SERVICE_RULES:

        raise HTTPException(

            status_code=400,

            detail="Unknown service."

        )
 
    if not appointment.clientName.strip():

        raise HTTPException(

            status_code=400,

            detail="Client name is required."

        )
 
    if not appointment.clientEmail.strip():

        raise HTTPException(

            status_code=400,

            detail="Client email is required."

        )
 
    # --------------------------------------------------------

    # CHECK AVAILABILITY

    # --------------------------------------------------------
 
    if appointment_conflicts(

        appointment.serviceId,

        appointment.date,

        appointment.time,

        appointment.replaceId,

    ):

        raise HTTPException(

            status_code=409,

            detail=(

                "That time was just booked by someone else. "

                "Please choose another time."

            )

        )
 
    # --------------------------------------------------------

    # CREATE APPOINTMENT

    # --------------------------------------------------------
 
    appointment_ref = (

        db.collection("appointments")

        .document()

    )
 
    appointment_data = {

        "id": appointment_ref.id,
 
        "userId": (

            logged_in_user["uid"]

            if logged_in_user

            else None

        ),
 
        "serviceId": appointment.serviceId,
 
        "date": appointment.date,
 
        "time": appointment.time,
 
        "clientName": appointment.clientName.strip(),
 
        "clientEmail": (

            appointment.clientEmail

            .strip()

            .lower()

        ),
 
        "clientPhone": appointment.clientPhone,
 
        "notes": appointment.notes,
 
        "status": "Confirmed",
 
        "createdAt": current_time(),
 
        "rescheduledFrom": appointment.replaceId,

    }
 
    appointment_ref.set(

        appointment_data

    )
 
    # --------------------------------------------------------

    # IF RESCHEDULING, MARK OLD APPOINTMENT

    # --------------------------------------------------------
 
    if appointment.replaceId:
 
        old_ref = (

            db.collection("appointments")

            .document(appointment.replaceId)

        )
 
        old_document = old_ref.get()
 
        if old_document.exists:
 
            old_ref.update({

                "status": "Rescheduled"

            })
 
    # --------------------------------------------------------

    # AUDIT LOG

    # --------------------------------------------------------
 
    action = (

        f"Booked {appointment.serviceId} "

        f"for {appointment.date} "

        f"{appointment.time}"

    )
 
    if appointment.replaceId:
 
        action = (

            f"Rescheduled appointment to "

            f"{appointment.date} "

            f"{appointment.time}"

        )
 
    write_audit(

        appointment.clientName,

        action

    )
 
    return {

        "success": True,

        "appointment": appointment_data,

    }
 
 
# ============================================================

# CLIENT - GET MY APPOINTMENTS

# ============================================================
 
@app.get("/appointments/my")

def get_my_appointments(

    authorization: Optional[str] = Header(default=None),

):
 
    user = require_user(

        authorization

    )
 
    uid = user["uid"]
 
    email = (

        user.get("email", "")

        .strip()

        .lower()

    )
 
    results = {}
 
    # --------------------------------------------------------

    # APPOINTMENTS CONNECTED TO FIREBASE UID

    # --------------------------------------------------------
 
    uid_documents = (

        db.collection("appointments")

        .where("userId", "==", uid)

        .stream()

    )
 
    for document in uid_documents:
 
        results[document.id] = (

            document.to_dict()

        )
 
    # --------------------------------------------------------

    # ALSO FIND GUEST APPOINTMENTS BY EMAIL

    # --------------------------------------------------------
 
    if email:
 
        email_documents = (

            db.collection("appointments")

            .where("clientEmail", "==", email)

            .stream()

        )
 
        for document in email_documents:
 
            results[document.id] = (

                document.to_dict()

            )
 
    appointments = list(

        results.values()

    )
 
    appointments.sort(

        key=lambda item: (

            item.get("date", ""),

            item.get("time", ""),

        )

    )
 
    return {

        "success": True,

        "appointments": appointments,

    }
 
 
# ============================================================

# CLIENT - CANCEL APPOINTMENT

# ============================================================
 
@app.patch("/appointments/{appointment_id}/cancel")

def cancel_appointment(

    appointment_id: str,

    authorization: Optional[str] = Header(default=None),

):
 
    user = require_user(

        authorization

    )
 
    appointment_ref = (

        db.collection("appointments")

        .document(appointment_id)

    )
 
    document = appointment_ref.get()
 
    if not document.exists:
 
        raise HTTPException(

            status_code=404,

            detail="Appointment not found."

        )
 
    appointment = document.to_dict()
 
    user_email = (

        user.get("email", "")

        .lower()

    )
 
    owns_appointment = (

        appointment.get("userId") == user["uid"]

        or

        appointment.get(

            "clientEmail",

            ""

        ).lower() == user_email

    )
 
    if not owns_appointment:
 
        raise HTTPException(

            status_code=403,

            detail="You cannot cancel this appointment."

        )
 
    appointment_ref.update({

        "status": "Cancelled by client"

    })
 
    write_audit(

        user_email,

        (

            f"Cancelled appointment "

            f"{appointment_id}"

        )

    )
 
    return {

        "success": True,

        "message": "Appointment cancelled."

    }
 
 
# ============================================================

# CLIENT - SAVE PROFILE

# ============================================================
 
@app.put("/profile")

def save_profile(

    profile: ProfileInput,

    authorization: Optional[str] = Header(default=None),

):
 
    user = require_user(

        authorization

    )
 
    uid = user["uid"]
 
    profile_data = {

        "firstName": profile.firstName,

        "lastName": profile.lastName,

        "email": profile.email.lower(),

        "phone": profile.phone,
 
        # Default role for normal users

        "role": "client",

    }
 
    user_ref = (

        db.collection("users")

        .document(uid)

    )
 
    existing_document = user_ref.get()
 
    # Do not accidentally replace an admin role

    if existing_document.exists:
 
        existing = existing_document.to_dict()
 
        if existing.get("role") == "admin":

            profile_data["role"] = "admin"
 
    user_ref.set(

        profile_data,

        merge=True

    )
 
    return {

        "success": True,

        "profile": profile_data,

    }
 
 
# ============================================================

# CLIENT - GET PROFILE

# ============================================================
 
@app.get("/profile")

def get_profile(

    authorization: Optional[str] = Header(default=None),

):
 
    user = require_user(

        authorization

    )
 
    document = (

        db.collection("users")

        .document(user["uid"])

        .get()

    )
 
    if not document.exists:
 
        return {

            "success": True,

            "profile": None,

        }
 
    return {

        "success": True,

        "profile": document.to_dict(),

    }
 
 
# ============================================================

# PUBLIC - GET BLOCKED TIMES

# ============================================================
 
@app.get("/blocked-times")

def get_blocked_times():
 
    documents = (

        db.collection("blockedTimes")

        .stream()

    )
 
    blocks = []
 
    for document in documents:
 
        block = document.to_dict()
 
        block["id"] = document.id
 
        blocks.append(block)
 
    return {

        "success": True,

        "blockedTimes": blocks,

    }
 
 
# ============================================================

# ADMIN - GET ALL APPOINTMENTS

# ============================================================
 
@app.get("/admin/appointments")

def get_all_appointments(

    authorization: Optional[str] = Header(default=None),

):
 
    require_admin(

        authorization

    )
 
    documents = (

        db.collection("appointments")

        .stream()

    )
 
    appointments = []
 
    for document in documents:
 
        appointment = (

            document.to_dict()

        )
 
        appointment["id"] = (

            document.id

        )
 
        appointments.append(

            appointment

        )
 
    appointments.sort(

        key=lambda item: (

            item.get("date", ""),

            item.get("time", ""),

        )

    )
 
    return {

        "success": True,

        "appointments": appointments,

    }
 
 
# ============================================================

# ADMIN - CHANGE APPOINTMENT STATUS

# ============================================================
 
@app.patch("/admin/appointments/{appointment_id}/status")

def update_appointment_status(

    appointment_id: str,

    update: AppointmentStatusUpdate,

    authorization: Optional[str] = Header(default=None),

):
 
    user = require_admin(

        authorization

    )
 
    if update.status not in APPOINTMENT_STATUSES:
 
        raise HTTPException(

            status_code=400,

            detail="Invalid appointment status."

        )
 
    appointment_ref = (

        db.collection("appointments")

        .document(appointment_id)

    )
 
    document = appointment_ref.get()
 
    if not document.exists:
 
        raise HTTPException(

            status_code=404,

            detail="Appointment not found."

        )
 
    appointment = document.to_dict()
 
    appointment_ref.update({

        "status": update.status

    })
 
    write_audit(

        user.get("email", "Admin"),

        (

            f"Changed "

            f"{appointment.get('clientName')}'s "

            f"{appointment.get('date')} "

            f"{appointment.get('time')} "

            f"appointment to "

            f"'{update.status}'"

        )

    )
 
    return {

        "success": True,

        "status": update.status,

    }
 
 
# ============================================================

# ADMIN - ADD BLOCKED TIME

# ============================================================
 
@app.post("/admin/blocked-times")

def add_blocked_time(

    block: BlockedTimeCreate,

    authorization: Optional[str] = Header(default=None),

):
 
    user = require_admin(

        authorization

    )
 
    if (

        time_to_minutes(block.start)
>=

        time_to_minutes(block.end)

    ):
 
        raise HTTPException(

            status_code=400,

            detail="End time must be after start time."

        )
 
    block_ref = (

        db.collection("blockedTimes")

        .document()

    )
 
    block_data = {

        "id": block_ref.id,

        "date": block.date,

        "start": block.start,

        "end": block.end,

        "reason": block.reason,

    }
 
    block_ref.set(

        block_data

    )
 
    write_audit(

        user.get("email", "Admin"),

        (

            f"Blocked "

            f"{block.date} "

            f"{block.start}-{block.end} "

            f"({block.reason})"

        )

    )
 
    return {

        "success": True,

        "blockedTime": block_data,

    }
 
 
# ============================================================

# ADMIN - REMOVE BLOCKED TIME

# ============================================================
 
@app.delete("/admin/blocked-times/{block_id}")

def remove_blocked_time(

    block_id: str,

    authorization: Optional[str] = Header(default=None),

):
 
    user = require_admin(

        authorization

    )
 
    block_ref = (

        db.collection("blockedTimes")

        .document(block_id)

    )
 
    document = block_ref.get()
 
    if not document.exists:
 
        raise HTTPException(

            status_code=404,

            detail="Blocked time not found."

        )
 
    block = document.to_dict()
 
    block_ref.delete()
 
    write_audit(

        user.get("email", "Admin"),

        (

            f"Removed blocked time "

            f"{block.get('date')} "

            f"{block.get('start')}-"

            f"{block.get('end')}"

        )

    )
 
    return {

        "success": True,

        "message": "Blocked time removed.",

    }
 
 
# ============================================================

# ADMIN - AUDIT LOG

# ============================================================
 
@app.get("/admin/audit")

def get_audit_log(

    authorization: Optional[str] = Header(default=None),

):
 
    require_admin(

        authorization

    )
 
    documents = (

        db.collection("auditLog")

        .stream()

    )
 
    entries = []
 
    for document in documents:
 
        entry = document.to_dict()
 
        entry["id"] = document.id
 
        entries.append(entry)
 
    entries.sort(

        key=lambda entry: entry.get("at", ""),

        reverse=True,

    )
 
    return {

        "success": True,

        "audit": entries[:200],

    }
 
 
# ============================================================

# RUN

# ============================================================
 
if __name__ == "__main__":
 
    import uvicorn
 
    uvicorn.run(

        "main:app",

        host="0.0.0.0",

        port=8000,

        reload=True,

    )
 