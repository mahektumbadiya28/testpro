from django.contrib import admin
from .models import Event

@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = (
        'id',
        'name',
        'location',
        'deadline',
        'host',
        'prize',
        'created_at'
    )
    search_fields = ('name', 'location', 'host', 'categories', 'raw_data')
    list_filter = ('host', 'deadline', 'created_at')
