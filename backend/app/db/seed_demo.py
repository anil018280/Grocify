"""Idempotent demo user & sample data seeder for Expo and local demos."""

from datetime import date, timedelta

from sqlalchemy import select

from app.core.security import hash_password
from app.db.session import SessionLocal
from app.models import (
    CartItem,
    HouseholdMember,
    NutritionEntry,
    PantryItem,
    SavedRecipe,
    User,
    UserProfile,
    WasteLog,
    WeeklyMealPlan,
)

DEMO_EMAIL = "demo@grocify.app"
DEMO_PASSWORD = "Demo1234!"


def seed_demo_data() -> None:
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == DEMO_EMAIL))
        if not user:
            user = User(
                name="Grocify Demo",
                email=DEMO_EMAIL,
                password_hash=hash_password(DEMO_PASSWORD),
            )
            user.profile = UserProfile(
                household_size=3,
                calorie_target=2100,
                preferred_cuisines=["Indian", "Mediterranean", "Italian"],
                dietary_preferences=["High-Protein"],
                allergies=["Peanuts"],
                cooking_skill="Intermediate",
                max_prep_minutes=30,
                notify_email_enabled=True,
                notify_push_enabled=True,
                notify_days_threshold=3,
                notification_email=DEMO_EMAIL,
            )
            db.add(user)
            db.commit()
            db.refresh(user)
        else:
            user.password_hash = hash_password(DEMO_PASSWORD)
            if not user.profile:
                user.profile = UserProfile(notification_email=DEMO_EMAIL)
            db.commit()

        existing_pantry = db.scalar(select(PantryItem.id).where(PantryItem.user_id == user.id))
        if existing_pantry is not None:
            return

        pantry_items = [
            PantryItem(user_id=user.id, name="Baby Spinach", quantity=2, unit="bags", category="Produce", location="Fridge", days_left=2, price=3.49, nutrition={"calories": 23, "protein": 2.9, "carbs": 3.6, "fat": 0.4, "fiber": 2.2}),
            PantryItem(user_id=user.id, name="Greek Yogurt", quantity=1, unit="tub", category="Dairy", location="Fridge", days_left=2, price=4.99, nutrition={"calories": 130, "protein": 15, "carbs": 6, "fat": 4, "fiber": 0}),
            PantryItem(user_id=user.id, name="Paneer Cubes", quantity=2, unit="packs", category="Dairy", location="Fridge", days_left=5, price=5.49, nutrition={"calories": 265, "protein": 18, "carbs": 3, "fat": 20, "fiber": 0}),
            PantryItem(user_id=user.id, name="Cherry Tomatoes", quantity=1, unit="pint", category="Produce", location="Fridge", days_left=3, price=3.29, nutrition={"calories": 27, "protein": 1.3, "carbs": 5.8, "fat": 0.3, "fiber": 1.8}),
            PantryItem(user_id=user.id, name="Frozen Blueberries", quantity=2, unit="bags", category="Produce", location="Freezer", days_left=45, price=4.79, nutrition={"calories": 84, "protein": 1.1, "carbs": 21, "fat": 0.5, "fiber": 3.6}),
            PantryItem(user_id=user.id, name="Edamame Pods", quantity=1, unit="bag", category="Produce", location="Freezer", days_left=60, price=3.59, nutrition={"calories": 120, "protein": 11, "carbs": 9, "fat": 5, "fiber": 5}),
            PantryItem(user_id=user.id, name="Basmati Rice", quantity=3, unit="lbs", category="Grains", location="Pantry", days_left=180, price=6.49, nutrition={"calories": 205, "protein": 4.3, "carbs": 45, "fat": 0.4, "fiber": 0.6}),
            PantryItem(user_id=user.id, name="Sriracha Sauce", quantity=1, unit="bottle", category="Condiments", location="Side Door", days_left=90, price=3.99, nutrition={"calories": 15, "protein": 0.3, "carbs": 3, "fat": 0.2, "fiber": 0.2}),
        ]
        db.add_all(pantry_items)

        db.add_all([
            CartItem(user_id=user.id, name="Extra Virgin Olive Oil", quantity=1, price=8.99),
            CartItem(user_id=user.id, name="Organic Chickpeas", quantity=2, price=2.49),
            CartItem(user_id=user.id, name="Almond Milk", quantity=1, price=3.79),
        ])

        db.add_all([
            NutritionEntry(user_id=user.id, item_name="Greek Yogurt & Blueberry Bowl", servings=1, calories=290, protein=18, carbs=31, fat=6, fiber=4),
            NutritionEntry(user_id=user.id, item_name="Palak Paneer with Basmati Rice", servings=1, calories=560, protein=26, carbs=52, fat=24, fiber=5),
            NutritionEntry(user_id=user.id, item_name="Edamame & Tomato Quinoa Salad", servings=1, calories=380, protein=19, carbs=44, fat=11, fiber=8),
        ])

        today = date.today()
        monday = today - timedelta(days=today.weekday())
        db.add_all([
            WeeklyMealPlan(user_id=user.id, week_start=monday, day="Monday", title="Palak Paneer & Basmati Rice", servings=2, ingredients=["Baby Spinach", "Paneer Cubes", "Basmati Rice"], missing_ingredients=[]),
            WeeklyMealPlan(user_id=user.id, week_start=monday, day="Tuesday", title="Mediterranean Chickpea Tomato Bowl", servings=2, ingredients=["Cherry Tomatoes", "Organic Chickpeas", "Extra Virgin Olive Oil"], missing_ingredients=["Organic Chickpeas", "Extra Virgin Olive Oil"]),
            WeeklyMealPlan(user_id=user.id, week_start=monday, day="Wednesday", title="Berry Protein Yogurt Parfait & Edamame", servings=2, ingredients=["Greek Yogurt", "Frozen Blueberries", "Edamame Pods"], missing_ingredients=[]),
        ])

        db.add_all([
            SavedRecipe(
                user_id=user.id,
                title="Quick 20-Min Spinach Paneer Skillet",
                summary="High-protein weeknight skillet using expiring Baby Spinach and Paneer Cubes.",
                cuisine="Indian",
                prep_minutes=10,
                cook_minutes=12,
                estimated_calories_per_serving=440,
                estimated_cost=7.50,
                ingredients=["Baby Spinach", "Paneer Cubes", "Cherry Tomatoes", "Basmati Rice"],
                steps=["Saute diced tomatoes with spices for 3 minutes.", "Fold in Baby Spinach until wilted and add Paneer Cubes.", "Simmer 5 minutes and serve over steamed Basmati Rice."],
                substitutions=["Tofu instead of Paneer"],
                nutrition_note="24g protein per serving; zero-waste priority use of expiring spinach.",
                rating=5,
            ),
            SavedRecipe(
                user_id=user.id,
                title="Blueberry Greek Yogurt Protein Bowl",
                summary="5-minute breakfast bowl clearing Greek Yogurt before expiry.",
                cuisine="Mediterranean",
                prep_minutes=5,
                cook_minutes=0,
                estimated_calories_per_serving=290,
                estimated_cost=3.80,
                ingredients=["Greek Yogurt", "Frozen Blueberries"],
                steps=["Scoop Greek Yogurt into bowl.", "Top with thawed Frozen Blueberries."],
                substitutions=["Chia seeds for extra fiber"],
                nutrition_note="18g protein, 4g fiber.",
                rating=4,
            ),
        ])

        db.add_all([
            HouseholdMember(owner_id=user.id, member_name="Anil Kumar Bandaru", member_email="anil@grocify.app", role="Admin", status="Active"),
            HouseholdMember(owner_id=user.id, member_name="Sanjushree Golla", member_email="sanjushree@grocify.app", role="Editor", status="Active"),
        ])

        db.add_all([
            WasteLog(user_id=user.id, item_name="Half Avocado", quantity=1, unit="pcs", estimated_value=1.50, co2_kg=0.45, reason="Overripe"),
            WasteLog(user_id=user.id, item_name="Cilantro Bunch", quantity=1, unit="bunch", estimated_value=1.29, co2_kg=0.32, reason="Wilted in Fridge"),
        ])

        db.commit()
    finally:
        db.close()


if __name__ == "__main__":
    seed_demo_data()
    print(f"Seeded demo account: {DEMO_EMAIL}")
