from rest_framework import serializers
from .models import Event

class EventSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = [
                    "id", "name", "tagline", "participants", "deadline", "location",
                    "prize", "host", "categories", "description", "raw_data",
                    "register_url",   # ← ADD THIS
                    "created_at", "updated_at"
                ]

class EventPublicSerializer(serializers.ModelSerializer):
    class Meta:
        model = Event
        fields = [
            "id", "name", "tagline", "participants", "deadline",
            "location", "prize", "host", "categories",
            "register_url", "created_at", "updated_at",
        ]
