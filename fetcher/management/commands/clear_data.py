from django.core.management.base import BaseCommand
from fetcher.models import Event
from fetcher.utils.mongo import events_collection

class Command(BaseCommand):
    help = 'Clears all data from SQLite and MongoDB'

    def handle(self, *args, **options):
        # 1. Clear SQLite
        count_sqlite, _ = Event.objects.all().delete()
        self.stdout.write(self.style.SUCCESS(f'Deleted {count_sqlite} events from SQLite.'))

        # 2. Clear MongoDB
        # Check if events_collection is the dummy wrapper or real pymongo collection
        if hasattr(events_collection, 'delete_many'):
            result = events_collection.delete_many({})
            self.stdout.write(self.style.SUCCESS(f'Deleted {result.deleted_count} documents from MongoDB.'))
        else:
            self.stdout.write(self.style.WARNING('MongoDB collection not configured or is dummy. Skipping MongoDB clear.'))
