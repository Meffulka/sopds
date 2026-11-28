from django.core.management.base import BaseCommand
from django.core.management import call_command
from django.db import transaction

from opds_catalog import annotations, opdsdb
from opds_catalog import models
from opds_catalog.models import Counter
from opds_catalog.search import normalize_search


class Command(BaseCommand):
    help = 'Utils for SOPDS.'
    verbose = False
        
    def add_arguments(self, parser):
        parser.add_argument('command', action="store", nargs='*', help='Use [ clear | info | save_mygenres | load_mygenres | setconf | getconf | pg_optimize | renormalize | fill_annotations ]')
        parser.add_argument('--verbose',action='store_true', dest='verbose', default=False, help='Set verbosity level for books collection scan.')  
        parser.add_argument('--nogenres',action='store_true', dest='nogenres', default=False, help='Not install genres fom fixtures.')              
        parser.add_argument('--batch-size', action='store', type=int, dest='batch_size', default=5000, help='Rows per batch for renormalize.')

    def handle(self, *args, **options):
        action = options['command'][0] 
        
        self.verbose = options['verbose']
        self.nogenres = options['nogenres']
               
        if action=='clear':
            self.stdout.write('Clear book database.')
            self.clear()        
        elif action == "info":
            self.info()
        elif action == "save_mygenres":
            self.save_mygenres()
        elif action == "load_mygenres":
            self.load_mygenres()
        elif action == "setconf":
            self.confparam = options['command'][1] if len(options['command'])>1 else None
            self.confvalue = options['command'][2] if len(options['command'])>2 else None
            self.setconf(self.confparam, self.confvalue)         
        elif action == "getconf":
            self.confparam = options['command'][1] if len(options['command'])>1 else None
            self.getconf(self.confparam)
        elif action == "pg_optimize":
            self.pg_optimize()
        elif action == "renormalize":
            self.renormalize(options['batch_size'])
        elif action == "fill_annotations":
            filled, failed = annotations.fill_annotations(batch_size=options['batch_size'])
            self.stdout.write('Annotations filled: %s, failed: %s' % (filled, failed))

    def clear(self):
        with transaction.atomic():
            opdsdb.clear_all(self.verbose)
        if not self.nogenres:
            call_command('loaddata', 'genre.json')
        Counter.objects.update_known_counters()
        opdsdb.pg_optimize(False)
        
    def renormalize(self, batch_size=5000):
        """Recompute search columns from title/full_name/ser with normalize_search, in pk batches."""
        columns = ((models.Book, 'title', 'search_title', models.SIZE_BOOK_TITLE),
                   (models.Author, 'full_name', 'search_full_name', models.SIZE_AUTHOR_NAME),
                   (models.Series, 'ser', 'search_ser', models.SIZE_SERIES))
        for model, src, dst, size in columns:
            updated = 0
            last_id = 0
            while True:
                rows = list(model.objects.filter(id__gt=last_id).order_by('id').only('id', src, dst)[:batch_size])
                if not rows:
                    break
                last_id = rows[-1].id
                changed = []
                for row in rows:
                    value = normalize_search(getattr(row, src))[:size]
                    if getattr(row, dst) != value:
                        setattr(row, dst, value)
                        changed.append(row)
                if changed:
                    with transaction.atomic():
                        model.objects.bulk_update(changed, [dst])
                    updated += len(changed)
            self.stdout.write('%s: updated %s' % (model.__name__, updated))

    def info(self):
        Counter.objects.update_known_counters()
        self.stdout.write('Books count    = %s'%Counter.objects.get_counter(models.counter_allbooks))
        self.stdout.write('Catalogs count = %s'%Counter.objects.get_counter(models.counter_allcatalogs))
        self.stdout.write('Authors count  = %s'%Counter.objects.get_counter(models.counter_allauthors))
        self.stdout.write('Genres count   = %s'%Counter.objects.get_counter(models.counter_allgenres))
        self.stdout.write('Series count   = %s'%Counter.objects.get_counter(models.counter_allseries))  
        
    def save_mygenres(self):     
        call_command('dumpdata', 'opds_catalog.genre','--output','opds_catalog/fixtures/mygenres.json')
        self.stdout.write('Genre dump saved in opds_catalog/fixtures/mygenres.json')
        
    def load_mygenres(self):  
        opdsdb.clear_genres(self.verbose)   
        call_command('loaddata', 'mygenres.json')
        Counter.objects.update_known_counters()
        self.stdout.write('Genres load from opds_catalog/fixtures/mygenres.json')
        
    def setconf(self, confparam, confvalue):  
        if confparam and confvalue:
            call_command('constance', 'set',confparam, confvalue)
            self.stdout.write('Config parameter %s set to %s'%(confparam, confvalue))
            
            
    def getconf(self, confparam):  
        if confparam:
            call_command('constance', 'get', confparam)
        else:
            call_command('constance', 'list')

    def pg_optimize(self):
        opdsdb.pg_optimize(True)


            

