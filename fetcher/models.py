from django.db import models

class Event(models.Model):
    name = models.CharField(max_length=400, blank=True)
    tagline = models.CharField(max_length=500, null=True, blank=True)
    participants = models.CharField(max_length=200, null=True, blank=True)
    deadline = models.CharField(max_length=200, null=True, blank=True)
    location = models.CharField(max_length=200, null=True, blank=True)
    prize = models.CharField(max_length=200, null=True, blank=True)
    host = models.CharField(max_length=200, null=True, blank=True)
    categories = models.CharField(max_length=300, null=True, blank=True)
    description = models.TextField(null=True, blank=True)
    raw_data = models.TextField()
    register_url = models.URLField(max_length=500, null=True, blank=True)   # ← NEW
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.name
