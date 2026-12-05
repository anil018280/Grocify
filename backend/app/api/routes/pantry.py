from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_db
from app.models.cart import CartItem
from app.models.pantry import PantryItem
from app.models.user import User
from app.models.waste_log import WasteLog
from app.schemas.pantry import PantryItemCreate, PantryItemResponse, PantryListResponse, PantryScanRequest, PantryScanResponse
from app.services.barcode_lookup import lookup_barcode
from app.services.blackboard import blackboard
from app.services.pantry_scanner import scan_pantry_photo


router = APIRouter(prefix="/pantry", tags=["pantry"])


@router.get("", response_model=PantryListResponse)
def list_pantry(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> PantryListResponse:
    items = db.scalars(select(PantryItem).where(PantryItem.user_id == current_user.id).order_by(PantryItem.id.desc())).all()
    return PantryListResponse(
        pantry=[
            PantryItemResponse(
                id=item.id,
                name=item.name,
                quantity=item.quantity,
                unit=item.unit,
                category=item.category,
                location=getattr(item, "location", "Home") or "Home",
                days_left=item.days_left,
                price=item.price,
                nutrition=item.nutrition,
            )
            for item in items
        ]
    )


@router.put("", response_model=PantryListResponse)
def replace_pantry(
    pantry: list[PantryItemCreate],
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PantryListResponse:
    db.execute(delete(PantryItem).where(PantryItem.user_id == current_user.id))
    db.add_all(
        [
            PantryItem(
                user_id=current_user.id,
                name=item.name,
                quantity=item.quantity,
                unit=item.unit,
                category=item.category,
                location=getattr(item, "location", "Home") or "Home",
                days_left=item.days_left,
                price=item.price,
                nutrition=item.nutrition.model_dump(),
            )
            for item in pantry
        ]
    )
    db.commit()
    blackboard.invalidate(current_user.id, "recommendations")
    return list_pantry(db=db, current_user=current_user)


@router.post("/scan-photo", response_model=PantryScanResponse)
def scan_photo(
    payload: PantryScanRequest,
    current_user: User = Depends(get_current_user),
) -> PantryScanResponse:
    if not payload.image_data_url.startswith("data:image/"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Upload a valid image file (PNG, JPG, or WEBP).",
        )
    try:
        return scan_pantry_photo(payload.image_data_url, scan_type=payload.scan_type)
    except RuntimeError as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Could not analyze the pantry photo. Please check your OpenAI API key/model and try again.",
        ) from exc


@router.get("/barcode/{code}")
def get_barcode_product(code: str, current_user: User = Depends(get_current_user)) -> dict:
    if not code.strip().isdigit() or len(code.strip()) < 6:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Enter a valid numeric barcode (6+ digits).")
    return lookup_barcode(code)


class FridgeDoorEventRequest(BaseModel):
    image_data_url: str | None = None
    scenario: str = "produce"
    action: str = "restock"


@router.post("/fridge-door-event")
def simulate_fridge_door_event(
    payload: FridgeDoorEventRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Simulate a 3-camera fridge-door-open trigger (restock or consume + auto-cart)."""
    shelf_scan = scan_pantry_photo(payload.image_data_url or "", scan_type="pantry", scenario=payload.scenario)
    door_scan = scan_pantry_photo("", scan_type="pantry", scenario="door_sauces")
    freezer_scan = scan_pantry_photo("", scan_type="pantry", scenario="deep_freezer")

    existing_items = db.scalars(select(PantryItem).where(PantryItem.user_id == current_user.id)).all()
    by_name = {item.name.lower(): item for item in existing_items}
    cart_names = {c.name.lower() for c in db.scalars(select(CartItem).where(CartItem.user_id == current_user.id)).all()}

    added: list[str] = []
    updated: list[str] = []
    consumed: list[str] = []
    auto_cart_added: list[str] = []
    door_sauces_detected: list[str] = []
    freezer_items_detected: list[str] = []
    detections: list[dict] = []

    def _process(detected, zone: str = "shelf", conf: int = 96) -> None:
        key = detected.name.strip().lower()
        match = by_name.get(key)
        zone_label = "Side Door" if zone == "door" else "Deep Freezer" if zone == "freezer" else "Main Shelf"
        detections.append({"name": detected.name, "zone": zone_label, "confidence": conf, "days_left": detected.days_left})
        if zone == "door":
            door_sauces_detected.append(detected.name)
        elif zone == "freezer":
            freezer_items_detected.append(detected.name)

        if payload.action == "consume":
            if match:
                match.quantity = round(float(match.quantity) - 1.0, 2)
                consumed.append(match.name)
                if match.quantity <= 0:
                    db.delete(match)
                    if key not in cart_names:
                        db.add(CartItem(user_id=current_user.id, name=detected.name, quantity=1, price=max(1.0, float(detected.price))))
                        cart_names.add(key)
                        auto_cart_added.append(detected.name)
            return

        if match:
            match.quantity = round(float(match.quantity) + 1.0, 2)
            match.days_left = min(int(match.days_left), max(0, int(detected.days_left)))
            updated.append(match.name)
        else:
            new_item = PantryItem(
                user_id=current_user.id,
                name=detected.name,
                quantity=max(1.0, float(detected.quantity)),
                unit=detected.unit or "pcs",
                category=detected.category or "Produce",
                location="Freezer" if zone == "freezer" else "Home",
                days_left=max(0, int(detected.days_left)),
                price=max(0.0, float(detected.price)),
                nutrition=detected.nutrition.model_dump(),
            )
            db.add(new_item)
            by_name[key] = new_item
            added.append(detected.name)

    for idx, item in enumerate(shelf_scan.items):
        _process(item, zone="shelf", conf=max(89, 98 - idx * 2))
    for idx, item in enumerate(door_scan.items):
        _process(item, zone="door", conf=max(87, 95 - idx * 2))
    for idx, item in enumerate(freezer_scan.items):
        _process(item, zone="freezer", conf=max(88, 97 - idx * 2))

    db.commit()
    blackboard.invalidate(current_user.id, "recommendations")
    refreshed = list_pantry(db=db, current_user=current_user)

    trigger_label = (
        "Door Opened -> Consume Detected -> Pantry Updated & Empty Items Added to Cart"
        if payload.action == "consume"
        else "Door Opened -> Light ON -> Main Shelf + Side-Door Sauces + Deep Freezer Scanned"
    )

    return {
        "event_id": f"fridge-{int(datetime.now(timezone.utc).timestamp())}",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "action": payload.action,
        "trigger": trigger_label,
        "summary": f"{shelf_scan.summary} {door_scan.summary} {freezer_scan.summary}",
        "added_items": added,
        "updated_items": updated,
        "consumed_items": consumed,
        "auto_cart_added": auto_cart_added,
        "door_sauces_detected": door_sauces_detected,
        "freezer_items_detected": freezer_items_detected,
        "detections": detections,
        "total_pantry_count": len(refreshed.pantry),
        "pantry": refreshed.pantry,
    }


@router.get("/waste-log")
def get_waste_log(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> dict:
    logs = db.scalars(select(WasteLog).where(WasteLog.user_id == current_user.id).order_by(WasteLog.id.desc())).all()
    total_value = round(sum(float(w.estimated_value) for w in logs), 2)
    total_co2 = round(sum(float(w.co2_kg) for w in logs), 2)
    return {
        "total_wasted_items": len(logs),
        "total_value_lost": total_value,
        "total_co2_kg": total_co2,
        "waste_logs": [
            {
                "id": w.id,
                "item_name": w.item_name,
                "quantity": w.quantity,
                "unit": w.unit,
                "estimated_value": w.estimated_value,
                "co2_kg": w.co2_kg,
                "reason": w.reason,
                "created_at": w.created_at.isoformat(),
            }
            for w in logs
        ],
    }


@router.delete("/waste-log", status_code=status.HTTP_204_NO_CONTENT)
def clear_waste_log(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)) -> None:
    db.execute(delete(WasteLog).where(WasteLog.user_id == current_user.id))
    db.commit()


@router.post("/garbage-camera-event")
def simulate_garbage_camera_event(
    payload: FridgeDoorEventRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Simulate a smart trash-bin camera scanning discarded food, logging waste, and deducting from pantry."""
    waste_scan = scan_pantry_photo(payload.image_data_url or "", scan_type="pantry", scenario="garbage_waste")
    existing_items = db.scalars(select(PantryItem).where(PantryItem.user_id == current_user.id)).all()
    by_name = {item.name.lower(): item for item in existing_items}

    logged_items: list[str] = []
    deducted_from_pantry: list[str] = []
    detections: list[dict] = []

    for idx, wasted in enumerate(waste_scan.items):
        key = wasted.name.strip().lower()
        match = by_name.get(key)
        est_val = round(float(wasted.price), 2)
        co2 = round(max(0.2, float(wasted.quantity) * 0.45), 2)
        if match:
            deducted_from_pantry.append(match.name)
            match.quantity = round(float(match.quantity) - 1.0, 2)
            if match.quantity <= 0:
                db.delete(match)
        db.add(
            WasteLog(
                user_id=current_user.id,
                item_name=wasted.name,
                quantity=max(1.0, float(wasted.quantity)),
                unit=wasted.unit or "pcs",
                estimated_value=est_val,
                co2_kg=co2,
                reason="Compost / Spoiled (Bin Cam)",
            )
        )
        logged_items.append(wasted.name)
        detections.append({"name": wasted.name, "confidence": max(88, 97 - idx * 3), "value": est_val, "co2_kg": co2})

    db.commit()
    blackboard.invalidate(current_user.id, "recommendations")
    waste_summary = get_waste_log(db=db, current_user=current_user)

    return {
        "event_id": f"waste-{int(datetime.now(timezone.utc).timestamp())}",
        "trigger": "Bin Lid Opened -> Waste Cam ON -> Discarded Food Logged & Deducted",
        "summary": waste_scan.summary,
        "prevention_tip": (
            f"Tip: Plan a rescue recipe for {logged_items[0]} 2 days earlier to save ~${waste_summary['total_value_lost']:.2f}."
            if logged_items
            else ""
        ),
        "logged_items": logged_items,
        "deducted_from_pantry": deducted_from_pantry,
        "detections": detections,
        **waste_summary,
    }
