# -*- coding: utf-8 -*-

import os
import time
import datetime
import logging
import re
import json

from book_tools.format import create_bookfile
from book_tools.format.util import strip_symbols

from django.utils.translation import gettext as _

from opds_catalog import opdsdb
from opds_catalog import inpx_parser
import zipfile

from opds_catalog.ziputil import open_zip

from constance import config
from django.conf import settings

from django.db import transaction


from opds_catalog import annotations
from sopds import constance_cache
from opds_catalog.models import Book, bauthor, bgenre, bseries
from opds_catalog.models import SIZE_AUTHOR_NAME, SIZE_BOOK_FILENAME, SIZE_BOOK_PATH, SIZE_GENRE, SIZE_SERIES

class opdsScanner:
    def __init__(self, logger=None):
        self.fullang = None
        try:
            # open file with language dictionary. Missing languages cann be add manualy
            with open(config.SOPDS_ROOT_LIB+"/Languages.txt","r") as f:
                data = f.read()
            self.fullang = json.loads(data)
        except FileNotFoundError:
            # standard set of languages, some may be missing.
            self.fullang = {"AZ":"Азербайджанский","SQ":"Албанский","EN-US":"Амер. английский","EN":"Английский","HYE":"Армянский","HY":"Армянский","BA":"Башкирский",
                            "BE":"Белорусский","BG":"Болгарский","HU":"Венгерский","VI":"Вьетнамский","EL":"Греческий","KA":"Грузинский","DA":"Датский","HE":"Иврит",
                            "IO":"Идо","ID":"Индонезийский","GA":"Ирландский","IS":"Исландский","ES":"Испанский","SP":"Испанский","IT":"Итальянский","KK":"Казахский",
                            "CA":"Каталанский","ZH":"Китайский","KO":"Корейский","LV":"Латвийский","LA":"Латинский","LT":"Литовский","MK":"Македонский","DE":"Немецкий",
                            "NE":"Непальский","NL":"Нидерландский","NO":"Норвежский","IE":"Окциденталь","PL":"Польский","PT":"Португальский","RO":"Румынский",
                            "RU":"Русский","RU~":"Русский","RU-RU":"Русский","RU-":"Русский","UND":"Русский","SR":"Сербский","SK":"Словацкий","TG":"Таджикский",
                            "TT":"Татарский","TR":"Турецкий","UZ":"Узбекский","UA":"Украинский","UK":"Украинский","FI":"Финский","FR":"Французский","HR":"Хорватский","CU":"Церк. Славянский",
                            "CE":"Чеченский","CS":"Чешский","CV":"Чувашский","SV":"Шведский","EO":"Эсперанто","ET":"Эстонский","SH":"Якутский","SAH":"Якутский","JA":"Японский"}

        if logger:
            self.logger = logger
        else:
            self.logger = logging.getLogger('')
            self.logger.setLevel(logging.CRITICAL)
        self.init_stats()

    def init_stats(self):
        self.t1=datetime.timedelta(seconds=time.time())
        self.t2=self.t1
        self.t3=self.t1
        self.books_added = 0
        self.books_skipped = 0
        self.books_deleted = 0
        self.arch_scanned = 0
        self.arch_skipped = 0
        self.bad_archives = 0
        self.bad_books = 0
        self.books_in_archives = 0
        self.reset_caches()

    def reset_caches(self):
        """Per-scan lookups; dropped whenever a unit of work is rolled back."""
        self._authors = {}
        self._genres = {}
        self._series = {}
        self._cats = {}
        self._known = {}
        self._seen = []

    def log_options(self):
        self.logger.info(' ***** Starting sopds-scan...')
        self.logger.debug('OPTIONS SET')
        if config.SOPDS_ROOT_LIB!=None:       self.logger.debug('root_lib = %s'%config.SOPDS_ROOT_LIB)
        self.logger.debug('fb2toepub = %s'%settings.SOPDS_FB2TOEPUB)
        self.logger.debug('fb2tomobi = %s'%settings.SOPDS_FB2TOMOBI)
        self.logger.debug('temp_dir = %s'%settings.SOPDS_TEMP_DIR)
        if config.SOPDS_FB2SAX != None:       self.logger.info('FB2SAX = %s'%config.SOPDS_FB2SAX)


    def log_stats(self):
        self.t2=datetime.timedelta(seconds=time.time())
        self.logger.info('Books added      : '+str(self.books_added))
        self.logger.info('Books skipped    : '+str(self.books_skipped))
        self.logger.info('Bad books        : '+str(self.bad_books))
        if config.SOPDS_DELETE_LOGICAL:
            self.logger.info('Books deleted    : '+str(self.books_deleted))
        else:
            self.logger.info('Books DB entries deleted : '+str(self.books_deleted))
        self.logger.info('Books in archives: '+str(self.books_in_archives))
        self.logger.info('Archives scanned : '+str(self.arch_scanned))
        self.logger.info('Archives skipped : '+str(self.arch_skipped))
        self.logger.info('Bad archives     : '+str(self.bad_archives))

        t=self.t2-self.t1
        seconds=t.seconds%60
        minutes=((t.seconds-seconds)//60)%60
        hours=t.seconds//3600
        self.logger.info('Time estimated:'+str(hours)+' hours, '+str(minutes)+' minutes, '+str(seconds)+' seconds.')

    # --- units of work -------------------------------------------------------

    def run_unit(self, label, func, *args):
        """Run one file / archive / INPX collection in its own transaction.

        A failure rolls back only this unit (books from other units stay), is logged,
        and leaves the unit's books unmarked so the next scan retries it.
        Returns True on success.
        """
        stats = (self.books_added, self.books_in_archives, self.books_skipped, self.arch_scanned)
        seen_before = len(self._seen)
        try:
            with transaction.atomic():
                func(*args)
                self.flush_seen()
            return True
        except Exception:
            self.logger.exception('Error while processing %s, skipped; it will be rescanned.' % label)
            (self.books_added, self.books_in_archives, self.books_skipped, self.arch_scanned) = stats
            del self._seen[seen_before:]
            self.reset_caches()
            return False

    def flush_seen(self):
        """Mark books found on disk as available (one UPDATE instead of one per book)."""
        if self._seen:
            Book.objects.filter(id__in=self._seen).update(avail=2)
            self._seen = []

    def is_book_file(self, name):
        return os.path.splitext(name)[1].lower() in config.SOPDS_BOOK_EXTENSIONS.split()

    def mark_known(self, name, rel_path):
        """True if the book is already in the DB (then it is queued to be marked available)."""
        path = rel_path[:SIZE_BOOK_PATH]
        known = self._known.get(path)
        if known is None:
            known = dict(Book.objects.filter(path=path).values_list('filename', 'id'))
            self._known[path] = known
        book_id = known.get(name[:SIZE_BOOK_FILENAME])
        if book_id is None:
            return False
        self._seen.append(book_id)
        return True

    def remember_book(self, book):
        self._known.setdefault(book.path, {})[book.filename] = book.id

    # --- cached lookups ------------------------------------------------------

    def catalog(self, rel_path, archive=0, size=0):
        cat = self._cats.get(rel_path)
        if cat is None:
            cat = opdsdb.addcattree(rel_path, archive, size)
            self._cats[rel_path] = cat
        return cat

    def author(self, name):
        key = name[:SIZE_AUTHOR_NAME]
        if key not in self._authors:
            self._authors[key] = opdsdb.addauthor(name)
        return self._authors[key]

    def genre(self, name):
        key = name[:SIZE_GENRE]
        if key not in self._genres:
            self._genres[key] = opdsdb.addgenre(name)
        return self._genres[key]

    def series(self, name):
        key = name[:SIZE_SERIES]
        if key not in self._series:
            self._series[key] = opdsdb.addseries(name)
        return self._series[key]

    def add_links(self, book, authors, genres, series_list):
        """Book relations in at most three INSERTs."""
        if authors:
            bauthor.objects.bulk_create([bauthor(book=book, author=self.author(a)) for a in authors])
        if genres:
            bgenre.objects.bulk_create([bgenre(book=book, genre=self.genre(g)) for g in genres])
        if series_list:
            bseries.objects.bulk_create([bseries(book=book, ser=self.series(s), ser_no=n) for s, n in series_list])

    # --- scan ----------------------------------------------------------------

    def scan_all(self):
        # constance settings are read once per scan instead of once per book
        with constance_cache.request_scope():
            self._scan_all()

    def _scan_all(self):
        self.init_stats()
        self.log_options()
        self.inp_cat = None
        self.zip_file = None
        self.rel_path = None

        opdsdb.avail_check_prepare()

        for full_path, dirs, files in os.walk(config.SOPDS_ROOT_LIB, followlinks=True):
            # Детерминированный порядок обхода (не зависит от ФС): стабильные id и логи
            dirs.sort()
            files.sort()
            # Если разрешена обработка inpx, то при нахождении inpx обрабатываем его и прекращаем обработку текущего каталога
            if config.SOPDS_INPX_ENABLE:
                inpx_files = [inpx for inpx in files if re.match('.*(.inpx|.INPX)$', inpx)]
                # Пропускаем обработку файлов в текущем каталоге, если найдены inpx
                if inpx_files:
                    for inpx_file in inpx_files:
                        file = os.path.join(full_path, inpx_file)
                        if not self.run_unit(file, self.processinpx, inpx_file, full_path, file):
                            self.bad_archives += 1
                    continue

            for name in files:
                file=os.path.join(full_path,name)
                (n,e)=os.path.splitext(name)
                if (e.lower() == '.zip'):
                    if config.SOPDS_ZIPSCAN:
                        if not self.run_unit(file, self.processzip, name, full_path, file):
                            self.bad_archives += 1
                elif self.is_book_file(name):
                    rel_path = os.path.relpath(full_path, config.SOPDS_ROOT_LIB)
                    if self.mark_known(name, rel_path):
                        self.books_skipped += 1
                        continue
                    if not self.run_unit(file, self.processfile, name, full_path, file, None, 0, None):
                        self.bad_books += 1
            self.flush_seen()

        if config.SOPDS_DELETE_LOGICAL:
            self.books_deleted = opdsdb.books_del_logical()
        else:
            self.books_deleted = opdsdb.books_del_phisical()

        if config.SOPDS_INPX_ENABLE and getattr(settings, 'SOPDS_INPX_FILL_ANNOTATIONS', False):
            filled, failed = annotations.fill_annotations()
            self.logger.info('INPX annotations filled: %s, failed: %s' % (filled, failed))

        self.log_stats()

    def inpskip_callback(self, inpx, inp_file, inp_size):

        self.rel_path=os.path.relpath(os.path.join(inpx,inp_file),config.SOPDS_ROOT_LIB)

        if config.SOPDS_INPX_SKIP_UNCHANGED and opdsdb.inp_skip(self.rel_path,inp_size):
            self.logger.info('Skip INP metafile '+inp_file+'. Not changed.')
            result = 1
        else:
            self.logger.info('Start process INP metafile = '+inp_file)
            self.inp_cat = opdsdb.addcattree(self.rel_path, opdsdb.CAT_INPX, inp_size)
            result = 0

        return result

    def inpx_callback(self, inpx, inp, meta_data):

        name = "%s.%s"%(meta_data[inpx_parser.sFile],meta_data[inpx_parser.sExt])

        annotation = annotations.ANNOTATION_NOT_YET
        lang=meta_data[inpx_parser.sLang].strip(strip_symbols)
        # get the language fullname, otherwise ISO-639-1 shortname
        lang = self.fullang.get(lang.upper(),lang)
        title=meta_data[inpx_parser.sTitle].strip(strip_symbols)
        docdate=meta_data[inpx_parser.sDate].strip(strip_symbols)
        # Find out series number
        if meta_data[inpx_parser.sSerNo]:
            serno = meta_data[inpx_parser.sSerNo]
            try:
                serno=int(re.sub(' ','',serno))
            except Exception as err:
                serno = 0
                self.logger.warning(name + ' Seriennumber parse error. (Error: %s)'%err)
        else:
            serno = 0

        rel_path_current = os.path.join(self.rel_path,meta_data[inpx_parser.sFolder])

        if self.mark_known(name, rel_path_current):
            self.books_skipped += 1
            return

        cat = self.catalog(rel_path_current, opdsdb.CAT_INP)
        book=opdsdb.addbook(name,rel_path_current,cat,meta_data[inpx_parser.sExt],title,annotation,docdate,lang,meta_data[inpx_parser.sSize],opdsdb.CAT_INP)
        self.remember_book(book)
        self.books_added+=1
        self.books_in_archives+=1
        self.logger.debug("Book "+rel_path_current+"/"+name+" Added ok.")

        self.add_links(book,
                       [a.replace(',', ' ') for a in meta_data[inpx_parser.sAuthor]],
                       [g.lower().strip(strip_symbols) for g in meta_data[inpx_parser.sGenre]],
                       [(s.strip(), serno) for s in meta_data[inpx_parser.sSeries]])

    def processinpx(self,name,full_path,file):
        rel_file=os.path.relpath(file,config.SOPDS_ROOT_LIB)
        inpx_size = os.path.getsize(file)
        if config.SOPDS_INPX_SKIP_UNCHANGED and opdsdb.inpx_skip(rel_file,inpx_size):
            self.logger.info('Skip INPX file = '+file+'. Not changed.')
        else:
            self.logger.info('Start process INPX file = '+file)
            opdsdb.addcattree(rel_file, opdsdb.CAT_INPX, inpx_size)
            inpx = inpx_parser.Inpx(file, self.inpx_callback, self.inpskip_callback)
            inpx.INPX_TEST_ZIP = config.SOPDS_INPX_TEST_ZIP
            inpx.INPX_TEST_FILES = config.SOPDS_INPX_TEST_FILES
            inpx.parse()

    def processzip(self,name,full_path,file):
        rel_file=os.path.relpath(file,config.SOPDS_ROOT_LIB)
        zsize = os.path.getsize(file)
        if opdsdb.arc_skip(rel_file,zsize):
            self.arch_skipped+=1
            self.logger.debug('Skip ZIP archive '+rel_file+'. Already scanned.')
        else:
            zip_process_error = 0
            try:
                with open_zip(file) as z:
                    cat = self.catalog(rel_file, opdsdb.CAT_ZIP, zsize)
                    for n in z.namelist():
                        if not self.is_book_file(n):
                            continue
                        if self.mark_known(n, rel_file):
                            self.books_skipped += 1
                            continue
                        try:
                            self.logger.debug('Start process ZIP file = '+file+' book file = '+n)
                            file_size=z.getinfo(n).file_size
                            with z.open(n) as bookfile:
                                self.processfile(n,file,bookfile,cat,opdsdb.CAT_ZIP,file_size)
                        except zipfile.BadZipFile:
                            self.logger.warning('Error processing ZIP file = '+file+' book file = '+n)
                            zip_process_error = 1
                self.arch_scanned+=1
            except zipfile.BadZipFile:
                self.logger.warning('Error while read ZIP archive. File '+file+' corrupt.')
                zip_process_error = 1
            self.bad_archives+=zip_process_error

    def processfile(self,name,full_path,file,cat,archive=0,file_size=None):
        """Add one new book (callers skip non-book and already known files)."""
        (n, e) = os.path.splitext(name)
        rel_path=os.path.relpath(full_path,config.SOPDS_ROOT_LIB)
        self.logger.debug("Attempt to add book "+rel_path+"/"+name)
        if file_size is None:
            file_size = os.path.getsize(file)
        try:
            if archive==0:
                cat=self.catalog(rel_path,archive)

            try:
                book_data = create_bookfile(file, name)
            except Exception as err:
                book_data = None
                self.logger.warning(rel_path + ' - ' + name + ' Book parse error, skipping... (Error: %s)'%err)
                self.bad_books += 1

            if book_data:
                lang = book_data.language_code.strip(strip_symbols) if book_data.language_code else ''
                # If the Languages.txt file exists
                if self.fullang:
                    # get the language fullname, otherwise ISO-639-1 shortname
                    lang = self.fullang.get(lang.upper(),lang)
                title = book_data.title.strip(strip_symbols) if book_data.title else n
                annotation = annotations.clean_annotation(book_data.description)
                docdate = book_data.docdate if book_data.docdate else ''

                book=opdsdb.addbook(name,rel_path,cat,e[1:],title,annotation,docdate,lang,file_size,archive)
                self.remember_book(book)
                self.books_added+=1

                if archive!=0:
                    self.books_in_archives+=1
                self.logger.debug("Book "+rel_path+"/"+name+" Added ok.")

                authors = []
                for a in book_data.authors:
                    author_name = a.get('name',_('Unknown author')).strip(strip_symbols)
                    # Если в имени автора нет запятой, то фамилию переносим из конца в начало
                    if author_name and author_name.find(',')<0:
                        author_names = author_name.split()
                        author_name = ' '.join([author_names[-1],' '.join(author_names[:-1])])
                    authors.append(author_name)

                series_list = []
                if book_data.series_info:
                    ser_no = book_data.series_info['index']  or '0'
                    ser_no = int(ser_no) if ser_no.isdigit() else 0
                    series_list.append((book_data.series_info['title'], ser_no))

                self.add_links(book, authors,
                               [genre.lower().strip(strip_symbols) for genre in book_data.tags],
                               series_list)
        except UnicodeEncodeError as err:
            self.logger.warning(rel_path + ' - ' + name + ' Book UnicodeEncodeError error, skipping... (Error: %s)' % err)
            self.bad_books += 1
