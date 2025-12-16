from typing import Optional, Type
from langchain_core.tools import BaseTool
from pydantic import BaseModel, Field
import json


class SavePreferenceInput(BaseModel):
    preference_type: str = Field(description="Type of preference (e.g., 'flight_class', 'hotel_rating', 'budget', 'interests', 'airline', 'hotel_chain')")
    preference_value: str = Field(description="The preference value to save")
    description: Optional[str] = Field(default=None, description="Optional description of why this preference was noted")


class GetPreferenceInput(BaseModel):
    preference_type: str = Field(description="Type of preference to retrieve (e.g., 'flight_class', 'hotel_rating', 'budget', 'interests')")


class SaveUserPreferenceTool(BaseTool):
    name: str = "save_user_preference"
    description: str = """Save a user preference for future trips. Use this when the user expresses a general preference.
    Examples:
    - "I always fly business class" -> save preference_type='flight_class', preference_value='business'
    - "I prefer 4-star hotels" -> save preference_type='hotel_rating', preference_value='4'
    - "I love museums and art galleries" -> save preference_type='interests', preference_value='museums,art'
    - "I only fly with Delta" -> save preference_type='airline', preference_value='Delta'
    """
    args_schema: Type[BaseModel] = SavePreferenceInput
    chat_store: any = None
    user_id: str = ""

    def _run(self, preference_type: str, preference_value: str, description: Optional[str] = None):
        try:
            preference_data = {
                "value": preference_value,
                "description": description
            }
            self.chat_store.store_user_preference(
                self.user_id,
                preference_type,
                json.dumps(preference_data)
            )
            print(f"[OK] Saved preference for {self.user_id}: {preference_type} = {preference_value}")
            return f"Saved preference: {preference_type} = {preference_value}"
        except Exception as e:
            print(f"[ERR] Error saving preference: {e}")
            return f"Error saving preference: {e}"


class GetUserPreferenceTool(BaseTool):
    name: str = "get_user_preference"
    description: str = """Retrieve a previously saved user preference. Use this to check if the user has expressed preferences before.
    Returns the preference value if found, or None if not found."""
    args_schema: Type[BaseModel] = GetPreferenceInput
    chat_store: any = None
    user_id: str = ""

    def _run(self, preference_type: str):
        try:
            prefs = self.chat_store.get_user_preferences(self.user_id)
            print(f"[GET] Retrieved {len(prefs)} preferences for {self.user_id}")
            for pref in prefs:
                print(f"  - {pref.get('preference_type')}: {pref.get('preference_data', {}).get('value')}")
                if pref.get('preference_type') == preference_type:
                    value = pref.get('preference_data', {}).get('value')
                    return f"User preference for {preference_type}: {value}"
            return f"No saved preference found for {preference_type}"
        except Exception as e:
            print(f"[ERR] Error getting preference: {e}")
            return f"Error getting preference: {e}"


class MemoryTool:
    def __init__(self, chat_store, user_id: str):
        self.chat_store = chat_store
        self.user_id = user_id

    def get_tools(self):
        return [
            SaveUserPreferenceTool(chat_store=self.chat_store, user_id=self.user_id),
            GetUserPreferenceTool(chat_store=self.chat_store, user_id=self.user_id)
        ]
