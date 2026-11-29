from random import randint

from django.db.models import Q
from django.http import HttpResponse
from django.shortcuts import render, redirect
from django.utils.cache import patch_vary_headers
from django.views.decorators.http import require_POST
from django.template.context_processors import csrf
from django.db.models import Count, Min
from django.utils.translation import gettext as _, pgettext
from django.contrib.auth import authenticate, login, logout, REDIRECT_FIELD_NAME
from django.contrib.auth.decorators import user_passes_test
from django.views.decorators.vary import vary_on_headers
from django.utils import translation
from django.urls import reverse, reverse_lazy
from django.utils.http import url_has_allowed_host_and_scheme

from opds_catalog import models
from opds_catalog.models import Book, Author, Series, bookshelf, Counter, Catalog, Genre, lang_menu, catalog_version
from opds_catalog import settings
from opds_catalog import search
from opds_catalog.services import book_files
from constance import config
from opds_catalog.pagination import PageWindow
from opds_catalog.annotations import ANNOTATION_NOT_YET
from opds_catalog.book_rows import book_item, book_page, with_relations

from sopds_web_backend.settings import HALF_PAGES_LINKS

# Search form scopes (header segmented switch) -> what to search.
SEARCH_SCOPES = ('all', 'title', 'author', 'series')
LIVE_SEARCH_MIN = 3


def is_htmx(request):
    return request.headers.get('HX-Request') == 'true'


def render_page(request, template, args):
    """Render a full page, or only its content blocks for an HTMX request."""
    if is_htmx(request):
        args['base_template'] = 'sopds_partial.html'
    paginator = args.get('paginator')
    if paginator:
        query = request.GET.copy()
        query['page'] = paginator['next_page_number']
        args['next_query'] = query.urlencode()
        query['page'] = 1
        args['first_query'] = query.urlencode()
    response = render(request, template, args)
    patch_vary_headers(response, ('HX-Request',))
    return response


def search_all_books(terms):
    """Header search scope 'all': title or author name contains ``terms``."""
    norm = search.normalize_search(terms)
    return (Book.objects.filter(Q(search_title__contains=norm) | Q(authors__search_full_name__contains=norm))
            .distinct().order_by('search_title', '-docdate'))


def alphabet_trail(chars):
    """'Мак' -> ['М', 'Ма', 'Мак'] for the drill-down breadcrumb."""
    return [chars[:i] for i in range(1, len(chars) + 1)]

def random_book():
    """A random book in two indexed queries (no OFFSET scan); never reads archives or writes."""
    max_id = Book.objects.exclude(avail=0).order_by('-id').values_list('id', flat=True).first()
    if max_id is None:
        return None
    book = Book.objects.exclude(avail=0).filter(id__gte=randint(1, max_id)).order_by('id').first()
    if book is not None and book.annotation == ANNOTATION_NOT_YET:
        book.annotation = ''
    return book


def sopds_login(function=None, redirect_field_name=REDIRECT_FIELD_NAME, url=None):
    actual_decorator = user_passes_test(
        lambda u: (u.is_authenticated if config.SOPDS_AUTH else True),
        login_url=reverse_lazy(url),
        redirect_field_name=redirect_field_name
    ) 
    if function:
        return actual_decorator(function)
    return actual_decorator

def sopds_processor(request):
    args={}
    args['app_title']=settings.TITLE
    args['sopds_auth']=config.SOPDS_AUTH
    args['sopds_version']=settings.VERSION
    args['alphabet'] = config.SOPDS_ALPHABET_MENU
    args['splititems'] = config.SOPDS_SPLITITEMS
    args['fb2tomobi'] = book_files.converter_available('mobi')
    args['fb2toepub'] = book_files.converter_available('epub')
    args['nozip'] = settings.NOZIP_FORMATS
    args['cache_t']=0
    # fragment cache key part: never share cached HTML between users or languages
    user_pk = getattr(getattr(request, 'user', None), 'pk', None)
    # catalog_version: a finished scan invalidates every cached fragment
    args['cache_vary'] = '%s:%s:%s' % (user_pk or 'anon', translation.get_language(), catalog_version())

    if config.SOPDS_ALPHABET_MENU:
        args['lang_menu'] = lang_menu
    
    if config.SOPDS_AUTH:
        user=request.user
        if user.is_authenticated:
            # one query; 'authors' stays a lazy queryset (the footer only shows titles/covers)
            shelf = bookshelf.objects.filter(user=user).select_related('book').order_by('-readtime')[:8]
            args['bookshelf'] = [{'id': row.id, 'readtime': row.readtime, 'book_id': row.book_id,
                                  'title': row.book.title, 'authors': row.book.authors.all()} for row in shelf]

    counters = list(Counter.obj.values('name', 'value', 'update_time'))
    stats = {c['name']: c['value'] for c in counters}
    stats['lastscan_date'] = next((c['update_time'] for c in counters if c['name'] == models.counter_allbooks), None)
    args['random_book'] = random_book() if stats.get(models.counter_allbooks) else None
    args['stats'] = stats
  
    return args

# Create your views here.
@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def SearchBooksView(request):
    #Read searchtype, searchterms, searchterms0, page from form
    args = {}
    args.update(csrf(request))

    args['current'] = 'search'
    scope = request.GET.get('scope')
    if scope not in SEARCH_SCOPES:
        scope = None
    if scope == 'author':
        return SearchAuthorsView(request)
    if scope == 'series':
        return SearchSeriesView(request)

    if request.GET:
        searchtype = 'm' if scope == 'title' else request.GET.get('searchtype', 'm')
        searchterms = request.GET.get('searchterms', '')
        page_num = int(request.GET.get('page', '1'))
        page_num = page_num if page_num>0 else 1
        args['scope'] = scope or ('title' if searchtype == 'm' else None)
        args['searchterms'] = searchterms

        if is_htmx(request) and (scope or searchtype == 'm') and len(searchterms.strip()) < LIVE_SEARCH_MIN:
            # live search fires from the header box; never run a 1-2 char "contains" scan
            args['short_query'] = True
            return render_page(request, 'sopds_books.html', args)

        if scope == 'all':
            searchtype = 'all'
            books = search_all_books(searchterms)
            args['breadcrumbs'] = [_('Books'), pgettext('noun', 'Search'), searchterms]
            args['searchobject'] = 'title'

        elif searchtype in search.SEARCH_LOOKUPS:
            books = search.search_books(searchtype, searchterms)
            args['breadcrumbs'] = [_('Books'),_('Поиск по названию'),searchterms]
            args['searchobject'] = 'title'

        elif searchtype == 'a':
            try:
                author_id = int(searchterms)
                author = Author.objects.get(id=author_id)
                #aname = "%s %s"%(author.last_name,author.first_name)
                aname = author.full_name
            except:
                author_id = 0
                aname = ""                  
            books = Book.objects.filter(authors=author_id).order_by('search_title','-docdate')  
            args['breadcrumbs'] = [_('Books'),_('Поиск по автору'),aname]   
            args['searchobject'] = 'author' 
            
        # Поиск книг по серии
        elif searchtype == 's':
            try:
                ser_id = int(searchterms)
                ser = Series.objects.get(id=ser_id).ser
            except:
                ser_id = 0
                ser = ""
            #books = Book.objects.filter(series=ser_id).order_by('search_title','-docdate')
            books = Book.objects.filter(series=ser_id).order_by('bseries__ser_no','search_title','-docdate')
            args['breadcrumbs'] = [_('Books'),_('Поиск по серии'),ser]
            args['searchobject'] = 'series'
            
        # Поиск книг по жанру
        elif searchtype == 'g':
            try:
                genre_id = int(searchterms)
                section = Genre.objects.get(id=genre_id).section
                subsection = Genre.objects.get(id=genre_id).subsection
                args['breadcrumbs'] = [_('Books'),_('Поиск по жанру'),section,subsection]
            except:
                genre_id = 0
                args['breadcrumbs'] = [_('Books'),_('Поиск по жанру')]
                
            books = Book.objects.filter(genres=genre_id).order_by('search_title','-docdate') 
            args['searchobject'] = 'genre'
                                   
        # Поиск книг на книжной полке            
        elif searchtype == 'u':
            if config.SOPDS_AUTH:
                books = Book.objects.filter(bookshelf__user=request.user).order_by('-bookshelf__readtime')
                args['breadcrumbs'] = [_('Books'),_('Bookshelf'),request.user.username]
                #books = bookshelf.objects.filter(user=request.user).select_related('book')              
            else:
                books=Book.objects.filter(id=0)     
                args['breadcrumbs'] = [_('Books'), _('Bookshelf')] 
            args['searchobject'] = 'title'
            args['isbookshelf'] = 1
                
        # Поиск дубликатов для книги            
        elif searchtype == 'd':
            #try:
            book_id = int(searchterms)
            mbook = Book.objects.get(id=book_id)
            books = search.book_doubles(mbook)
            args['breadcrumbs'] = [_('Books'),_('Doubles for book'),mbook.title]
            args['searchobject'] = 'title'
            
        # Поиск книги по ID. Хотел найти еще и дубликаты к книге, но почему-то не работает запрос правильно. Ума не приложу почему.    
        elif searchtype == 'i':
            try:
                book_id = int(searchterms)
                #mbook = Book.objects.get(id=book_id)
            except:
                book_id = 0
                #mbook = None
            books = Book.objects.filter(id=book_id) 
            mbook = books.first()
            args['breadcrumbs'] = [_('Books'), mbook.title if mbook else '']
            args['searchobject'] = 'title'
            args['detail'] = True
        
        # Фильтруем дубликаты и формируем выдачу затребованной страницы
        summary_DOUBLES_HIDE = config.SOPDS_DOUBLES_HIDE and (searchtype != 'd')
        items, op = book_page(books, page_num, config.SOPDS_MAXITEMS, summary_DOUBLES_HIDE,
                              lambda a, b: a.upper() == b.upper(), HALF_PAGES_LINKS, web=True,
                              user=request.user if config.SOPDS_AUTH else None)
              
        if searchtype == 'i' and items:
            # one book: show how many other editions exist (book_page only folds neighbours)
            items[0]['doubles'] = search.book_doubles(mbook).exclude(avail=0).count()

        args['paginator'] = op.get_data_dict()
        args['total'] = op.total
        args['searchtype']=searchtype;
        args['books']=items   
        args['cache_id']='books:%s:%s:%s'%(searchterms,searchtype,op.number)
        # changes on bookshelf should be refreshed immediatelly
        if searchtype == 'u':
            args['cache_t'] = 0
        else:
            args['cache_t'] = config.SOPDS_CACHE_TIME
        
    return render_page(request, 'sopds_books.html', args)

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def SearchSeriesView(request):
    #Read searchtype, searchterms, searchterms0, page from form
    args = {}
    args.update(csrf(request))

    if request.GET:
        searchtype = request.GET.get('searchtype', 'm')
        searchterms = request.GET.get('searchterms', '')
        #searchterms0 = int(request.POST.get('searchterms0', ''))
        page_num = int(request.GET.get('page', '1'))
        page_num = page_num if page_num>0 else 1
        
        series = search.search_series(searchtype, searchterms)

        #if len(series)>0:
        #    series = series.order_by('ser')   
        series = series.annotate(count_book=Count('book')).distinct().order_by('search_ser') 
            
        # Создаем результирующее множество
        series_count = series.count()
        op = PageWindow(series_count, page_num, config.SOPDS_MAXITEMS, HALF_PAGES_LINKS)        
        items = []
        for row in series[op.start:op.stop]:
            #p = {'id':row.id, 'ser':row.ser, 'lang_code': row.lang_code, 'book_count': Book.objects.filter(series=row).count()}
            p = {'id':row.id, 'ser':row.ser, 'lang_code': row.lang_code, 'book_count': row.count_book}
            items.append(p)                     
              
        args['paginator'] = op.get_data_dict()
        args['searchterms']=searchterms;
        args['searchtype']=searchtype;
        args['series']=items     
        args['searchobject'] = 'series'
        args['current'] = 'search'        
        args['breadcrumbs'] = [_('Series'),_('Search'),searchterms]
        args['total'] = op.total
        args['scope'] = 'series' if searchtype == 'm' else None
        args['cache_id']='series:%s:%s:%s'%(searchterms,searchtype,op.number)
        args['cache_t']=config.SOPDS_CACHE_TIME

    return render_page(request, 'sopds_series.html', args)

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def SearchAuthorsView(request):
    #Read searchtype, searchterms, searchterms0, page from form    
    args = {}
    args.update(csrf(request))

    if request.GET:
        searchtype = request.GET.get('searchtype', 'm')
        searchterms = request.GET.get('searchterms', '')
        #searchterms0 = int(request.POST.get('searchterms0', ''))
        page_num = int(request.GET.get('page', '1'))
        page_num = page_num if page_num>0 else 1
        
        authors = search.search_authors(searchtype, searchterms).annotate(book_count=Count('book'))
                        
        # Создаем результирующее множество
        authors_count = authors.count()
        op = PageWindow(authors_count, page_num, config.SOPDS_MAXITEMS, HALF_PAGES_LINKS)        
        items = []
        
        for row in authors[op.start:op.stop]:
            p = {'id':row.id, 'full_name':row.full_name, 'lang_code': row.lang_code, 'book_count': row.book_count}
            items.append(p)                     
            
        args['paginator'] = op.get_data_dict()              
        args['searchterms']=searchterms;
        args['searchtype']=searchtype;
        args['authors']=items     
        args['searchobject'] = 'author'
        args['current'] = 'search'       
        args['breadcrumbs'] = [_('Authors'),_('Search'),searchterms]
        args['total'] = op.total
        args['scope'] = 'author' if searchtype == 'm' else None
        args['cache_id']='authors:%s:%s:%s'%(searchterms,searchtype,op.number)
        args['cache_t']=config.SOPDS_CACHE_TIME

    return render_page(request, 'sopds_authors.html', args)

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def CatalogsView(request):   
    args = {}

    if request.GET:
        cat_id = request.GET.get('cat', None)
        page_num = int(request.GET.get('page', '1'))   
    else:
        cat_id = None
        page_num = 1

    try:
        if cat_id is not None:
            cat = Catalog.objects.get(id=cat_id)
        else:
            cat = Catalog.objects.get(parent__id=cat_id)
    except Catalog.DoesNotExist:
        cat = None
    
    catalogs_list = Catalog.objects.filter(parent=cat).order_by("cat_name")
    catalogs_count = catalogs_list.count()
    books_list = Book.objects.filter(catalog=cat).exclude(avail=0).order_by("search_title")
    books_count = books_list.count()
    
    # Получаем результирующий список
    op = PageWindow(catalogs_count + books_count, page_num, config.SOPDS_MAXITEMS, HALF_PAGES_LINKS)
    (c0, c1), (b0, b1) = op.split(catalogs_count)
    items = []
    
    for row in catalogs_list[c0:c1]:
        p = {'is_catalog':1, 'title': row.cat_name,'id': row.id, 'cat_type':row.cat_type, 'parent_id':row.parent_id}       
        items.append(p)
          
    shelf_user = request.user if config.SOPDS_AUTH else None
    for row in with_relations(books_list, shelf_user)[b0:b1]:
        p = book_item(row, web=True, with_readtime=shelf_user is not None)
        p['is_catalog'] = 0
        items.append(p)
                    
    args['paginator'] = op.get_data_dict()
    args['items']=items
    args['cat_id'] = cat_id
    args['current'] = 'catalog'     
    
    breadcrumbs_list = []
    if cat:
        while (cat.parent):
            breadcrumbs_list.insert(0, (cat.cat_name, cat.id))
            cat = cat.parent
        breadcrumbs_list.insert(0, (_('ROOT'), 0))  
    #breadcrumbs_list.insert(0, (_('Catalogs'),-1))    
    args['breadcrumbs_cat'] =  breadcrumbs_list  
    args['breadcrumbs'] =  [_('Catalogs')]
    args['cache_id'] = '%s:%s:%s' % (args['current'],cat_id, op.number)
    args['cache_t'] = config.SOPDS_CACHE_TIME
      
    return render_page(request, 'sopds_catalogs.html', args)  

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def BooksView(request):   
    args = {}

    if request.GET:
        lang_code = search.parse_lang_code(request.GET.get('lang', '0'))
        chars = request.GET.get('chars', '')
    else:
        lang_code = 0
        chars = ''

    items = search.alphabet(Book, 'search_title', chars, lang_code)
          
    args['items']=items
    args['current'] = 'book'      
    args['lang_code'] = lang_code   
    args['breadcrumbs'] =  [_('Books'),_('Select'),lang_menu[lang_code],chars]
    args['cache_id'] = '%s:%s:%s' % (args['current'],lang_code, chars)
    args['cache_t'] = config.SOPDS_CACHE_TIME
      
    args['chars'] = chars
    args['trail'] = alphabet_trail(chars)
    return render_page(request, 'sopds_selectbook.html', args)      

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def AuthorsView(request):   
    args = {}

    if request.GET:
        lang_code = search.parse_lang_code(request.GET.get('lang', '0'))
        chars = request.GET.get('chars', '')
    else:
        lang_code = 0
        chars = ''

    items = search.alphabet(Author, 'search_full_name', chars, lang_code)
          
    args['items']=items
    args['current'] = 'author'      
    args['lang_code'] = lang_code   
    args['breadcrumbs'] =  [_('Authors'),_('Select'),lang_menu[lang_code],chars]
    args['cache_id'] = '%s:%s:%s' % (args['current'],lang_code, chars)
    args['cache_t'] = config.SOPDS_CACHE_TIME
      
    args['chars'] = chars
    args['trail'] = alphabet_trail(chars)
    return render_page(request, 'sopds_selectauthor.html', args)

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def SeriesView(request):   
    args = {}

    if request.GET:
        lang_code = search.parse_lang_code(request.GET.get('lang', '0'))
        chars = request.GET.get('chars', '')
    else:
        lang_code = 0
        chars = ''

    items = search.alphabet(Series, 'search_ser', chars, lang_code)
          
    args['items']=items
    args['current'] = 'series'      
    args['lang_code'] = lang_code   
    args['breadcrumbs'] =  [_('Series'),_('Select'),lang_menu[lang_code],chars]
    args['cache_id'] = '%s:%s:%s' % (args['current'],lang_code, chars)
    args['cache_t'] = config.SOPDS_CACHE_TIME
      
    args['chars'] = chars
    args['trail'] = alphabet_trail(chars)
    return render_page(request, 'sopds_selectseries.html', args)

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def GenresView(request):   
    args = {}

    if request.GET:
        section_id = int(request.GET.get('section', '0'))  
    else:
        section_id = 0
        
    if section_id==0:
        items = Genre.objects.values('section').annotate(section_id=Min('id'), num_book=Count('book')).filter(num_book__gt=0).order_by('section')
        args['breadcrumbs'] =  [_('Genres'),_('Select')]
    else:
        section = Genre.objects.get(id=section_id).section
        items = Genre.objects.filter(section=section).annotate(num_book=Count('book')).filter(num_book__gt=0).values().order_by('subsection')   
        args['breadcrumbs'] =  [_('Genres'),_('Select'),section]   
          
    args['items']=items
    args['current'] = 'genre'  
    args['parent_id'] = section_id
    args['cache_id'] = '%s:%s' % (args['current'],section_id)
    args['cache_t'] = config.SOPDS_CACHE_TIME
       
    return render_page(request, 'sopds_selectgenres.html', args)

@require_POST
@sopds_login(url='web:login')
def BSDelView(request):
    """Remove one book from the user's bookshelf (POST + CSRF; GET is 405)."""
    try:
        book = int(request.POST.get('book', ''))
    except ValueError:
        return HttpResponse(status=400)
    if request.user.is_authenticated:
        bookshelf.objects.filter(user=request.user, book=book).delete()
    if is_htmx(request):
        return HttpResponse('')  # the shelf tile is swapped out with nothing
    return redirect("%s?searchtype=u" % reverse("web:searchbooks"))

@require_POST
@sopds_login(url='web:login')
def BSClearView(request):
    """Clear the user's bookshelf (POST + CSRF; GET is 405)."""
    if request.user.is_authenticated:
        bookshelf.objects.filter(user=request.user).delete()
    if is_htmx(request):
        return HttpResponse('', headers={'HX-Refresh': 'true'})
    return redirect("%s?searchtype=u" % reverse("web:searchbooks"))
    
def hello(request):
    args = {}
    args['breadcrumbs'] = [_('HOME')]
    return render(request, 'sopds_hello.html', args)

def LoginView(request):
    args = {}
    args['breadcrumbs'] = [_('Login')]
    args.update(csrf(request))
    try:
        username = request.POST['username']
        password = request.POST['password']
    except KeyError:
        return render(request, 'sopds_login.html', args)
    
    args['username'] = username
    next_url = request.GET.get('next', '')
    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()},
                                           require_https=request.is_secure()):
        next_url = reverse("web:main")

    user = authenticate(username=username, password=password)
    if user is not None:
        if user.is_active:
            login(request, user)
            return redirect(next_url)
        else:
            args['system_message']={'text':_('This account is not active!'),'type':'alert'}
            return handler403(request,args)
            #return render(request, 'sopds_login.html', args)
    else:
        args['system_message']={'text':_('User does not exist or the password is incorrect!'),'type':'alert'}
        return handler403(request,args)
        #return render(request, 'sopds_login.html', args)

    return handler403(request,args)
    #return render(request, 'sopds_login.html', args)

@vary_on_headers("Accept-Language")
@sopds_login(url='web:login')
def LogoutView(request):
    logout(request)
    args = {}
    args['breadcrumbs'] = [_('Logout')]
    return redirect(reverse('web:main'))

def handler403(request,args):
    response = render(request, 'sopds_login.html', args)
    response.status_code = 403
    return response
