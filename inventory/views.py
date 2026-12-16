import csv
import json
import re
import uuid
from decimal import Decimal, InvalidOperation
import pandas as pd
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Sum, Q, Count
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from .models import Product, ProductVariant, Sale, SalesOrder, StockAdjustment


def login_view(request):
    error = None
    username_value = ''
    next_url = request.POST.get('next') or request.GET.get('next') or ''

    if request.method == 'POST':
        username_value = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        remember_me = request.POST.get('remember_me') == 'on'

        if not username_value or not password:
            error = 'Please enter both username and password.'
        else:
            user = authenticate(request, username=username_value, password=password)
            if user is not None:
                login(request, user)
                if not remember_me:
                    request.session.set_expiry(0)
                else:
                    request.session.set_expiry(1209600)
                if next_url and url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
                    return redirect(next_url)
                return redirect('pos')
            else:
                error = 'Invalid username or password. Please try again.'

    return render(request, 'Pages/Login.html', {
        'page_title': 'Sign In',
        'error': error,
        'username_value': username_value,
        'next_url': next_url,
    })


def logout_view(request):
    logout(request)
    messages.info(request, 'You have been signed out.')
    return redirect('login')


def detect_category(name):
    cleaned = re.sub(r'(?i)\b(baby\s+bright(\s+philippines)?)\b', '', name).lower()
    if any(k in cleaned for k in ['mist', 'spray', 'perfume', 'cologne', 'fragrance']):
        return 'fragrance'
    if any(k in cleaned for k in ['body', 'scrub', 'lotion', 'bath', 'cleanser', 'peeling', 'sleeping mask']):
        return 'bath_and_body'
    if re.search(r'\b(eyeliner|eye\s*lighter|eyelighter|lashbrow|brow|eye\s*palette|eye\s*set|cornflower|eyes|mascara)\b', cleaned):
        return 'eyes'
    if any(k in cleaned for k in ['lip', 'tint', 'gloss', 'jelly', 'plump']):
        return 'lips'
    if any(k in cleaned for k in ['bb cream', 'powder', 'cushion', 'serum', 'foundation', 'blush', 'mask', 'facial', 'booster', 'gluta', 'aha', 'cica', 'sakura']):
        return 'face'
    return 'lips'


def _get_filtered_products(request, per_page=8):
    selected_category = request.GET.get('category', 'all').strip().lower()
    search_query = request.GET.get('q', '').strip()
    page_number = request.GET.get('page', 1)

    qs = Product.objects.prefetch_related('variants').all()
    if selected_category and selected_category != 'all':
        qs = qs.filter(category=selected_category)
    if search_query:
        qs = qs.filter(
            Q(name__icontains=search_query) |
            Q(variant__icontains=search_query) |
            Q(variants__name__icontains=search_query) |
            Q(variants__seller_sku__icontains=search_query) |
            Q(barcode__icontains=search_query)
        ).distinct()

    paginator = Paginator(qs, per_page)
    page_obj = paginator.get_page(page_number)
    return page_obj, qs, selected_category, search_query


@login_required
def pos_view(request):
    page_obj, _, selected_category, search_query = _get_filtered_products(request, per_page=9)
    return render(request, 'Pages/PosCatalog.html', {
        'page_title': 'Point of Sale & Catalog',
        'current_page': 'pos',
        'products': page_obj,
        'page_obj': page_obj,
        'selected_category': selected_category,
        'search_query': search_query,
    })


@login_required
def analytics_dashboard_view(request):
    period = request.GET.get('period', '30d').strip().lower()
    now = timezone.now()
    today = now.date()

    # Determine date range
    if period == 'today':
        start_date = today
        period_label = 'Today'
    elif period == '7d':
        start_date = today - timezone.timedelta(days=7)
        period_label = 'Last 7 Days'
    elif period == 'this_month':
        start_date = today.replace(day=1)
        period_label = 'This Month'
    elif period == 'all':
        start_date = None
        period_label = 'All Time'
    else:
        start_date = today - timezone.timedelta(days=30)
        period_label = 'Last 30 Days'
        period = '30d'

    orders_qs = SalesOrder.objects.all()
    sales_qs = Sale.objects.select_related('product', 'order').all()

    if start_date:
        orders_qs = orders_qs.filter(created_at__date__gte=start_date)
        sales_qs = sales_qs.filter(sold_at__date__gte=start_date)

    # 1. Primary KPIs
    total_revenue = orders_qs.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    total_orders = orders_qs.count()
    total_units_sold = sales_qs.aggregate(total=Sum('quantity_sold'))['total'] or 0
    avg_order_value = (total_revenue / total_orders) if total_orders > 0 else Decimal('0.00')

    # All-time stats for benchmark comparison
    all_orders = SalesOrder.objects.all()
    all_time_revenue = all_orders.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    all_time_orders = all_orders.count()

    # Today's quick numbers
    today_orders = SalesOrder.objects.filter(created_at__date=today)
    today_revenue = today_orders.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    today_orders_count = today_orders.count()

    # 2. Daily / Hourly Sales Trend for Chart.js
    if period == 'today':
        hourly_data = {}
        for h in range(8, 22):
            hourly_data[f"{h:02d}:00"] = Decimal('0.00')
        for order in today_orders:
            h_str = order.created_at.strftime('%H:00')
            if h_str in hourly_data:
                hourly_data[h_str] += order.total_amount
            else:
                hourly_data[h_str] = order.total_amount
        trend_labels = list(hourly_data.keys())
        trend_values = [float(v) for v in hourly_data.values()]
        trend_chart_title = "Today's Hourly Revenue (₱)"
    else:
        num_days = 7 if period == '7d' else (30 if period == '30d' else 14)
        trend_days = [today - timezone.timedelta(days=i) for i in range(num_days - 1, -1, -1)]
        daily_rev_map = {d: Decimal('0.00') for d in trend_days}
        daily_qs = SalesOrder.objects.filter(created_at__date__gte=trend_days[0])
        for order in daily_qs:
            d = order.created_at.date()
            if d in daily_rev_map:
                daily_rev_map[d] += order.total_amount
        trend_labels = [d.strftime('%b %d') for d in trend_days]
        trend_values = [float(daily_rev_map[d]) for d in trend_days]
        trend_chart_title = f"Daily Revenue Trend ({period_label}) (₱)"

    # 3. Payment Method Distribution
    payment_methods = ['Cash', 'GCash', 'Maya', 'Card']
    payment_labels = []
    payment_revenue = []
    payment_counts = []
    for pm in payment_methods:
        pm_orders = orders_qs.filter(payment_method__iexact=pm)
        pm_rev = pm_orders.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
        pm_count = pm_orders.count()
        payment_labels.append(pm)
        payment_revenue.append(float(pm_rev))
        payment_counts.append(pm_count)

    # 4. Top Best-Selling Products Ranking
    top_products_qs = (
        sales_qs.values('product__id', 'product__name', 'product__variant', 'product__price')
        .annotate(
            units_sold=Sum('quantity_sold'),
            revenue=Sum('total_amount'),
            transactions=Count('id')
        )
        .order_by('-units_sold')[:6]
    )
    top_products = []
    for item in top_products_qs:
        prod_obj = Product.objects.filter(id=item['product__id']).first()
        stock = prod_obj.total_stock if prod_obj else 0
        img = prod_obj.display_image if prod_obj else ''
        variant_display = item['product__variant'] or 'Standard'
        top_products.append({
            'name': item['product__name'],
            'variant': variant_display,
            'units_sold': item['units_sold'],
            'revenue': float(item['revenue']),
            'price': float(item['product__price']),
            'current_stock': stock,
            'image': img,
        })

    # 5. Inventory Health & Low Stock Risk
    all_products = Product.objects.prefetch_related('variants').all()
    out_of_stock_count = sum(1 for p in all_products if p.total_stock <= 0)
    low_stock_count = sum(1 for p in all_products if 0 < p.total_stock <= 5)
    healthy_stock_count = sum(1 for p in all_products if p.total_stock > 5)
    total_inventory_items = all_products.count()
    stock_risk_items = [p for p in all_products if p.total_stock <= 5][:6]

    return render(request, 'Pages/Analytics.html', {
        'page_title': 'Business Analytics',
        'current_page': 'analytics_dashboard',
        'period': period,
        'period_label': period_label,
        'total_revenue': total_revenue,
        'total_orders': total_orders,
        'total_units_sold': total_units_sold,
        'avg_order_value': avg_order_value,
        'all_time_revenue': all_time_revenue,
        'all_time_orders': all_time_orders,
        'today_revenue': today_revenue,
        'today_orders_count': today_orders_count,
        'trend_labels_json': json.dumps(trend_labels),
        'trend_values_json': json.dumps(trend_values),
        'trend_chart_title': trend_chart_title,
        'payment_labels_json': json.dumps(payment_labels),
        'payment_revenue_json': json.dumps(payment_revenue),
        'payment_counts_json': json.dumps(payment_counts),
        'top_products': top_products,
        'out_of_stock_count': out_of_stock_count,
        'low_stock_count': low_stock_count,
        'healthy_stock_count': healthy_stock_count,
        'total_inventory_items': total_inventory_items,
        'stock_risk_items': stock_risk_items,
    })


@login_required
def inventory_view(request):
    error = None

    if request.method == 'POST':
        product_id = request.POST.get('product_id', '').strip()
        barcode = request.POST.get('barcode', '').strip()
        name = request.POST.get('name', '').strip()
        category = request.POST.get('category', 'lips').strip().lower()
        valid_categories = dict(Product.CATEGORY_CHOICES)
        if category not in valid_categories:
            category = 'lips'
        price_raw = request.POST.get('price', '0').strip()
        uploaded_image = request.FILES.get('image')

        variant_names = request.POST.getlist('variant_name[]')
        variant_stocks = request.POST.getlist('variant_stock[]')
        variant_skus = request.POST.getlist('variant_sku[]')

        if not barcode:
            barcode = f"BB-{uuid.uuid4().hex[:6].upper()}"

        if not name:
            error = "Please enter the product name."
        else:
            try:
                price = Decimal(price_raw or '0.00')
            except (ValueError, InvalidOperation):
                error = "Invalid price format."

        cleaned_variants = []
        for idx, (v_name, v_stock) in enumerate(zip(variant_names, variant_stocks)):
            v_name_clean = v_name.strip()
            if not v_name_clean:
                continue
            try:
                s_val = max(0, int(v_stock or 0))
            except ValueError:
                s_val = 0
            sku_val = variant_skus[idx].strip() if idx < len(variant_skus) else ''
            cleaned_variants.append((v_name_clean, s_val, sku_val))

        if not cleaned_variants:
            cleaned_variants = [('Standard', 1, '')]

        total_qty = sum(s for _, s, _ in cleaned_variants)
        variant_summary_str = ', '.join(v for v, _, _ in cleaned_variants)[:255]

        if not error:
            existing_sku_map = {}
            if product_id:
                product = get_object_or_404(Product, pk=product_id)
                existing_sku_map = {v.name.lower(): v.seller_sku for v in product.variants.all() if v.seller_sku}
                product.barcode = barcode
                product.name = name
                product.category = category
                product.variant = variant_summary_str
                product.quantity = total_qty
                product.price = price
                if uploaded_image:
                    product.image = uploaded_image
                product.save()
            else:
                defaults = {
                    'name': name,
                    'category': category,
                    'variant': variant_summary_str,
                    'quantity': total_qty,
                    'price': price,
                }
                product, _ = Product.objects.update_or_create(
                    barcode=barcode,
                    defaults=defaults,
                )
                existing_sku_map = {v.name.lower(): v.seller_sku for v in product.variants.all() if v.seller_sku}
                if uploaded_image:
                    product.image = uploaded_image
                    product.save()

            product.variants.all().delete()
            for v_name_clean, s_val, sku_val in cleaned_variants:
                final_sku = sku_val or existing_sku_map.get(v_name_clean.lower(), '')
                ProductVariant.objects.create(
                    product=product,
                    name=v_name_clean,
                    seller_sku=final_sku,
                    stock=s_val,
                )
            messages.success(request, f'Product "{product.name}" saved successfully!')
            return redirect('inventory')
        else:
            messages.error(request, error)

    page_obj, filtered_qs, selected_category, search_query = _get_filtered_products(request, per_page=8)
    total_stock = ProductVariant.objects.filter(product__in=filtered_qs).aggregate(total=Sum('stock'))['total'] or 0
    total_products_count = filtered_qs.count()
    low_stock_count = ProductVariant.objects.filter(product__in=filtered_qs, stock__gt=0, stock__lte=5).values('product').distinct().count()
    out_of_stock_count = ProductVariant.objects.filter(product__in=filtered_qs, stock=0).values('product').distinct().count()

    return render(request, 'Pages/Inventory.html', {
        'page_title': 'Inventory',
        'current_page': 'inventory',
        'products': page_obj,
        'page_obj': page_obj,
        'selected_category': selected_category,
        'search_query': search_query,
        'total_stock': total_stock,
        'total_products_count': total_products_count,
        'low_stock_count': low_stock_count,
        'out_of_stock_count': out_of_stock_count,
        'error': error,
    })


@login_required
def sales_view(request):
    search_query = request.GET.get('q', '').strip()
    date_filter = request.GET.get('date', 'all').strip().lower()
    payment_filter = request.GET.get('payment', 'all').strip()
    page_number = request.GET.get('page', 1)
    per_page_param = request.GET.get('per_page', '10').strip()
    try:
        per_page = int(per_page_param)
        if per_page not in [5, 10, 20, 50]:
            per_page = 10
    except ValueError:
        per_page = 10

    qs = SalesOrder.objects.prefetch_related('items__product').all()

    now = timezone.now()
    today = now.date()

    if date_filter == 'today':
        qs = qs.filter(created_at__date=today)
    elif date_filter == 'yesterday':
        yesterday = today - timezone.timedelta(days=1)
        qs = qs.filter(created_at__date=yesterday)
    elif date_filter == 'this_week':
        week_start = today - timezone.timedelta(days=today.weekday())
        qs = qs.filter(created_at__date__gte=week_start)
    elif date_filter == 'this_month':
        qs = qs.filter(created_at__year=today.year, created_at__month=today.month)

    if payment_filter and payment_filter != 'all':
        qs = qs.filter(payment_method__iexact=payment_filter)

    if search_query:
        qs = qs.filter(
            Q(order_number__icontains=search_query) |
            Q(customer_name__icontains=search_query) |
            Q(items__product__name__icontains=search_query) |
            Q(items__variant_name__icontains=search_query)
        ).distinct()

    all_orders = SalesOrder.objects.all()
    total_revenue = all_orders.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    total_orders_count = all_orders.count()
    total_items_sold = all_orders.aggregate(total=Sum('total_items'))['total'] or 0

    today_orders_qs = all_orders.filter(created_at__date=today)
    today_revenue = today_orders_qs.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    today_orders_count = today_orders_qs.count()

    paginator = Paginator(qs, per_page)
    page_obj = paginator.get_page(page_number)

    return render(request, 'Pages/Sales.html', {
        'page_title': 'Sales Module',
        'current_page': 'sales',
        'orders': page_obj,
        'page_obj': page_obj,
        'search_query': search_query,
        'date_filter': date_filter,
        'payment_filter': payment_filter,
        'per_page': per_page,
        'total_revenue': total_revenue,
        'total_orders_count': total_orders_count,
        'total_items_sold': total_items_sold,
        'today_revenue': today_revenue,
        'today_orders_count': today_orders_count,
    })


@login_required
def void_sales_order(request, order_id):
    if request.method == 'POST':
        order = get_object_or_404(SalesOrder, pk=order_id)
        order_num = order.order_number
        with transaction.atomic():
            for sale_item in order.items.select_related('product').all():
                prod = sale_item.product
                v_name = sale_item.variant_name
                var_obj = prod.variants.filter(name=v_name).first() if v_name else None
                if var_obj:
                    var_obj.stock += sale_item.quantity_sold
                    var_obj.save()
                    prod.sync_variants()
                else:
                    prod.quantity += sale_item.quantity_sold
                    prod.save()
            order.items.all().delete()
            order.delete()
        messages.success(request, f'Order #{order_num} was voided/deleted and inventory stocks were returned.')
    return redirect('sales')


@login_required
def export_sales_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    filename = f"sales_report_{timezone.now().strftime('%Y%m%d_%H%M%S')}.csv"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow([
        'Order Number', 'Date & Time', 'Customer Name', 'Payment Method',
        'Total Items', 'Total Amount (PHP)', 'Items Breakdown'
    ])

    orders = SalesOrder.objects.prefetch_related('items__product').all()
    for o in orders:
        items_desc = []
        for itm in o.items.all():
            v_info = f" ({itm.variant_name})" if itm.variant_name and itm.variant_name != 'Standard' else ""
            items_desc.append(f"{itm.product.name}{v_info} x{itm.quantity_sold} @ \u20B1{itm.unit_price} = \u20B1{itm.total_amount}")
        writer.writerow([
            o.order_number,
            o.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            o.customer_name,
            o.payment_method,
            o.total_items,
            f"{o.total_amount:.2f}",
            " | ".join(items_desc)
        ])
    return response


@login_required
def variants_view(request):
    search_query = request.GET.get('q', '').strip()
    status_filter = request.GET.get('status', 'all').strip().lower()
    page_number = request.GET.get('page', 1)

    if request.method == 'POST':
        product_id = request.POST.get('product_id', '').strip()
        name = request.POST.get('name', '').strip()
        seller_sku = request.POST.get('seller_sku', '').strip()
        description = request.POST.get('description', '').strip()
        stock_raw = request.POST.get('stock', '0').strip()

        if not product_id:
            messages.error(request, 'Please select a product for this variant.')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        if not name:
            messages.error(request, 'Please enter a variant name.')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        product = get_object_or_404(Product, pk=product_id)

        try:
            stock_val = max(0, int(stock_raw or 0))
        except ValueError:
            messages.error(request, 'Invalid stock quantity.')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        if ProductVariant.objects.filter(product=product, name__iexact=name).exists():
            messages.error(request, f'Variant "{name}" already exists for "{product.name}".')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        if not product.has_variants:
            product.has_variants = True
            product.save(update_fields=['has_variants'])

        ProductVariant.objects.create(
            product=product,
            name=name,
            seller_sku=seller_sku,
            description=description,
            stock=stock_val,
        )
        product.sync_variants()
        messages.success(request, f'Variant "{name}" added to "{product.name}" (Stock: {stock_val} pcs).')
        return redirect(request.META.get('HTTP_REFERER', 'variants'))

    products_qs = Product.objects.prefetch_related('variants').all().order_by('name')

    if status_filter == 'enabled':
        products_qs = products_qs.filter(has_variants=True)
    elif status_filter == 'disabled':
        products_qs = products_qs.filter(has_variants=False)
    elif status_filter == 'low_stock':
        low_ids = [p.id for p in products_qs if p.total_stock <= 5]
        products_qs = products_qs.filter(id__in=low_ids)

    if search_query:
        products_qs = products_qs.filter(
            Q(name__icontains=search_query) |
            Q(barcode__icontains=search_query) |
            Q(variant__icontains=search_query) |
            Q(variants__name__icontains=search_query) |
            Q(variants__seller_sku__icontains=search_query)
        ).distinct()

    all_products_for_stats = Product.objects.prefetch_related('variants').all()
    total_products_count = all_products_for_stats.count()
    variants_enabled_count = all_products_for_stats.filter(has_variants=True).count()
    total_variants_count = ProductVariant.objects.count()
    total_stock_all = sum(p.total_stock for p in all_products_for_stats)

    paginator = Paginator(products_qs, 10)
    page_obj = paginator.get_page(page_number)

    status_options = [
        {'value': 'all', 'label': 'All Products', 'selected': status_filter == 'all'},
        {'value': 'enabled', 'label': 'Variants Enabled', 'selected': status_filter == 'enabled'},
        {'value': 'disabled', 'label': 'Variants Disabled', 'selected': status_filter == 'disabled'},
        {'value': 'low_stock', 'label': 'Low / Out of Stock', 'selected': status_filter == 'low_stock'},
    ]

    return render(request, 'Pages/Variants.html', {
        'page_title': 'Product List & Variants',
        'current_page': 'variants',
        'products_list': page_obj,
        'page_obj': page_obj,
        'search_query': search_query,
        'status_filter': status_filter,
        'status_options': status_options,
        'total_products_count': total_products_count,
        'variants_enabled_count': variants_enabled_count,
        'total_variants_count': total_variants_count,
        'total_stock_all': total_stock_all,
    })


@login_required
def toggle_product_variants(request, product_id):
    if request.method == 'POST':
        product = get_object_or_404(Product, pk=product_id)
        product.has_variants = not product.has_variants
        product.save(update_fields=['has_variants', 'updated_at'])
        if product.has_variants and not product.variants.exists():
            ProductVariant.objects.create(
                product=product,
                name='Standard',
                seller_sku=product.barcode,
                stock=product.quantity,
            )
        product.sync_variants()
        state_text = 'enabled' if product.has_variants else 'disabled'
        messages.success(request, f'Variants {state_text} for "{product.name}".')
    return redirect(request.META.get('HTTP_REFERER', 'variants'))


@login_required
def add_variant_stock(request, variant_id):
    if request.method == 'POST':
        variant = get_object_or_404(ProductVariant, pk=variant_id)
        add_qty_raw = request.POST.get('add_qty', '0').strip()
        try:
            add_qty = int(add_qty_raw or 0)
        except ValueError:
            add_qty = 0

        if add_qty <= 0:
            messages.error(request, 'Please enter a stock quantity greater than 0.')
        else:
            variant.stock += add_qty
            variant.save()
            variant.product.sync_variants()
            messages.success(request, f'Added +{add_qty} pcs to "{variant.product.name} - {variant.name}" (New Stock: {variant.stock} pcs).')
    return redirect(request.META.get('HTTP_REFERER', 'variants'))


@login_required
def add_product_stock(request, product_id):
    if request.method == 'POST':
        product = get_object_or_404(Product, pk=product_id)
        add_qty_raw = request.POST.get('add_qty', '0').strip()
        try:
            add_qty = int(add_qty_raw or 0)
        except ValueError:
            add_qty = 0

        if add_qty <= 0:
            messages.error(request, 'Please enter a stock quantity greater than 0.')
        else:
            product.quantity += add_qty
            product.save(update_fields=['quantity', 'updated_at'])
            messages.success(request, f'Added +{add_qty} pcs to "{product.name}" (New Stock: {product.quantity} pcs).')
    return redirect(request.META.get('HTTP_REFERER', 'variants'))


@login_required
def edit_variant(request, variant_id):
    if request.method == 'POST':
        variant = get_object_or_404(ProductVariant, pk=variant_id)
        parent_product = variant.product

        name = request.POST.get('name', '').strip()
        seller_sku = request.POST.get('seller_sku', '').strip()
        description = request.POST.get('description', '').strip()
        stock_raw = request.POST.get('stock', '0').strip()

        if not name:
            messages.error(request, 'Variant name cannot be empty.')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        try:
            stock_val = max(0, int(stock_raw or 0))
        except ValueError:
            messages.error(request, 'Invalid stock quantity.')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        conflict = ProductVariant.objects.filter(
            ~Q(pk=variant.id),
            product=parent_product,
            name__iexact=name,
        ).first()
        if conflict:
            messages.error(request, f'Variant "{name}" already exists for "{parent_product.name}".')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        variant.name = name
        variant.seller_sku = seller_sku
        variant.description = description
        variant.stock = stock_val
        variant.save()

        parent_product.sync_variants()
        messages.success(request, f'Variant "{name}" updated successfully!')
    return redirect(request.META.get('HTTP_REFERER', 'variants'))


@login_required
def delete_variant(request, variant_id):
    if request.method == 'POST':
        variant = get_object_or_404(ProductVariant, pk=variant_id)
        v_name = variant.name
        parent_product = variant.product
        variant.delete()
        parent_product.sync_variants()
        messages.success(request, f'Variant "{v_name}" deleted from "{parent_product.name}".')
    return redirect(request.META.get('HTTP_REFERER', 'variants'))


@login_required
def checkout_api(request):
    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Invalid request method.'}, status=405)

    try:
        payload = json.loads(request.body.decode('utf-8'))
        items = payload.get('items', [])
    except Exception:
        return JsonResponse({'ok': False, 'error': 'Invalid JSON payload.'}, status=400)

    if not items:
        return JsonResponse({'ok': False, 'error': 'Walang laman ang cart.'}, status=400)

    out_of_stock_errors = []
    validated_items = []

    for entry in items:
        product_id = entry.get('id')
        variant_name = (entry.get('variant') or '').strip()
        qty = max(1, int(entry.get('qty', 1)))
        product = Product.objects.filter(pk=product_id).first()
        if not product:
            out_of_stock_errors.append(f'Ang item na may ID #{product_id} ay wala na sa inventory.')
            continue

        variant_obj = None
        if product.has_variants:
            variant_obj = product.variants.filter(name=variant_name).first() if variant_name else product.variants.first()
        available_stock = variant_obj.stock if variant_obj else product.quantity

        var_label = f" ({variant_name})" if variant_name and variant_name != 'Standard' else ""

        if available_stock <= 0:
            out_of_stock_errors.append(f'OUT OF STOCK: Ang "{product.name}{var_label}" ay 0 na ang stock.')
        elif qty > available_stock:
            out_of_stock_errors.append(f'Kulang ang stock: Ang "{product.name}{var_label}" ay may {available_stock} pcs na lang (hinihingi: {qty}).')
        else:
            validated_items.append((product, variant_obj, variant_name, qty))

    if out_of_stock_errors:
        return JsonResponse({
            'ok': False,
            'error': 'Hindi ma-checkout dahil sa kakulangan ng stock:\n• ' + '\n• '.join(out_of_stock_errors),
            'errors': out_of_stock_errors,
        }, status=400)

    with transaction.atomic():
        today_str = timezone.now().strftime('%Y%m%d')
        count_today = SalesOrder.objects.filter(order_number__startswith=f"BB-{today_str}").count() + 1
        order_number = f"BB-{today_str}-{count_today:04d}"

        customer_name = (payload.get('customer_name') or '').strip() or 'Walk-in Customer'
        payment_method = (payload.get('payment_method') or 'Cash').strip() or 'Cash'

        total_order = Decimal('0.00')
        total_items_count = 0
        for product, variant_obj, variant_name, qty in validated_items:
            unit_price = product.selling_price
            line_total = unit_price * qty
            total_order += line_total
            total_items_count += qty

        sales_order = SalesOrder.objects.create(
            order_number=order_number,
            customer_name=customer_name,
            payment_method=payment_method,
            total_items=total_items_count,
            total_amount=total_order,
        )

        for product, variant_obj, variant_name, qty in validated_items:
            unit_price = product.selling_price
            line_total = unit_price * qty
            Sale.objects.create(
                order=sales_order,
                product=product,
                variant_name=variant_name,
                quantity_sold=qty,
                unit_price=unit_price,
                total_amount=line_total,
            )
            if variant_obj:
                variant_obj.stock = max(0, variant_obj.stock - qty)
                variant_obj.save()
                product.sync_variants()
            else:
                product.quantity = max(0, product.quantity - qty)
                product.save()

    return JsonResponse({
        'ok': True,
        'order_number': sales_order.order_number,
        'customer_name': sales_order.customer_name,
        'payment_method': sales_order.payment_method,
        'total_items': sales_order.total_items,
        'total_amount': f"{sales_order.total_amount:.2f}",
    })


@login_required
def update_variant_stock(request, variant_id):
    if request.method == 'POST':
        variant_obj = get_object_or_404(ProductVariant, pk=variant_id)
        new_stock_raw = request.POST.get('new_stock')
        if new_stock_raw is not None and str(new_stock_raw).strip() != '':
            try:
                new_val = max(0, int(new_stock_raw))
                old_val = variant_obj.stock
                variant_obj.stock = new_val
                variant_obj.save()
                variant_obj.product.sync_variants()
                if new_val != old_val:
                    messages.success(
                        request,
                        f'Updated stock for "{variant_obj.product.name} - {variant_obj.name}": {old_val} -> {new_val} pcs.'
                    )
            except ValueError:
                messages.error(request, 'Invalid stock value.')
            return redirect(request.META.get('HTTP_REFERER', 'variants'))

        change = request.POST.get('change')
        if change == 'inc':
            variant_obj.stock += 1
        elif change == 'dec' and variant_obj.stock > 0:
            variant_obj.stock -= 1
        variant_obj.save()
        variant_obj.product.sync_variants()
    return redirect(request.META.get('HTTP_REFERER', 'variants'))


@login_required
def update_stock(request, pk):
    if request.method == 'POST':
        product = get_object_or_404(Product, pk=pk)
        change = request.POST.get('change')
        if change == 'inc':
            product.quantity += 1
        elif change == 'dec' and product.quantity > 0:
            product.quantity -= 1
        product.save()
    return redirect('inventory')


@login_required
@transaction.atomic
def delete_product(request, pk):
    if request.method == 'POST':
        try:
            product = get_object_or_404(Product, pk=pk)
            name = product.name
            product.variants.all().delete()
            product.sales.all().delete()
            product.delete()
            messages.success(request, f'Product "{name}" deleted successfully.')
        except Exception as e:
            messages.error(request, f'Error deleting product: {str(e)}')
    return redirect('inventory')


@login_required
def import_inventory(request):
    if request.method != 'POST':
        return redirect('inventory')

    file = request.FILES.get('file')
    if not file:
        messages.error(request, 'Please select an Excel (.xlsx, .xls) or CSV file.')
        return redirect('inventory')

    filename = file.name.lower()
    if not (filename.endswith('.csv') or filename.endswith('.xlsx') or filename.endswith('.xls')):
        messages.error(request, 'Invalid file type. Please upload a .xlsx, .xls, or .csv file.')
        return redirect('inventory')

    try:
        if filename.endswith('.csv'):
            try:
                df = pd.read_csv(file, encoding='utf-8')
            except UnicodeDecodeError:
                file.seek(0)
                df = pd.read_csv(file, encoding='latin1')
        else:
            df = pd.read_excel(file)
    except Exception as e:
        messages.error(request, f'Failed to parse file: {str(e)}')
        return redirect('inventory')

    df.columns = [str(c).strip() for c in df.columns]

    col_master_code = next((c for c in df.columns if 'master' in c.lower() and 'code' in c.lower()), None)
    if not col_master_code:
        col_master_code = next((c for c in df.columns if any(k in c.lower() for k in ['barcode', 'code', 'sku'])), None)

    col_name = next((c for c in df.columns if c.lower() == 'name' or 'app name' in c.lower() or 'product' in c.lower()), None)
    col_stock = next((c for c in df.columns if c.lower() == 'total' or 'stock in hand' in c.lower() or 'stock' in c.lower() or 'qty' in c.lower()), None)
    col_cost = next((c for c in df.columns if 'cost' in c.lower() or 'price' in c.lower()), None)
    col_seller_sku = next((c for c in df.columns if 'seller' in c.lower() and 'sku' in c.lower()), None)

    if not col_master_code or not col_name:
        messages.error(request, f'Could not find required columns ("Master Code" and "Name"). Found columns: {", ".join(df.columns)}')
        return redirect('inventory')

    created_count = 0
    updated_count = 0
    skipped_count = 0

    with transaction.atomic():
        for _, row in df.iterrows():
            raw_code = str(row.get(col_master_code, '')).strip()
            if not raw_code or raw_code.lower() == 'nan':
                skipped_count += 1
                continue
            if raw_code.endswith('.0'):
                raw_code = raw_code[:-2]

            raw_name = str(row.get(col_name, '')).strip()
            if not raw_name or raw_name.lower() == 'nan':
                skipped_count += 1
                continue

            stock_val = 0
            if col_stock and pd.notna(row.get(col_stock)):
                try:
                    stock_val = max(0, int(float(row.get(col_stock))))
                except (ValueError, TypeError):
                    stock_val = 0
            if stock_val == 0 and 'Stock In Hand' in df.columns and pd.notna(row.get('Stock In Hand')):
                try:
                    stock_val = max(0, int(float(row.get('Stock In Hand'))))
                except (ValueError, TypeError):
                    pass

            price_val = Decimal('149.00')
            if col_cost and pd.notna(row.get(col_cost)):
                try:
                    cleaned_price = re.sub(r'[^\d.]', '', str(row.get(col_cost)))
                    if cleaned_price:
                        parsed_p = Decimal(cleaned_price)
                        if parsed_p > 0:
                            price_val = parsed_p
                except Exception:
                    pass

            if '___' in raw_name:
                parts = raw_name.split('___', 1)
                head_name = re.sub(r'\s+', ' ', parts[0]).strip()
                variant_name = parts[1].strip()
            elif ' - ' in raw_name:
                parts = raw_name.split(' - ', 1)
                head_name = re.sub(r'\s+', ' ', parts[0]).strip()
                variant_name = parts[1].strip()
            else:
                head_name = re.sub(r'\s+', ' ', raw_name).strip()
                variant_name = 'Standard'

            cat = detect_category(head_name)

            seller_sku_val = raw_code
            if col_seller_sku and pd.notna(row.get(col_seller_sku)):
                parsed_sku = str(row.get(col_seller_sku, '')).strip()
                if parsed_sku and parsed_sku.lower() != 'nan':
                    seller_sku_val = parsed_sku[:-2] if parsed_sku.endswith('.0') else parsed_sku

            product = Product.objects.filter(name__iexact=head_name).first()
            if not product:
                product = Product.objects.filter(barcode=raw_code).first()

            if not product:
                product = Product.objects.create(
                    barcode=raw_code,
                    name=head_name,
                    category=cat,
                    variant=variant_name,
                    quantity=stock_val,
                    price=price_val,
                )
                created_count += 1
            else:
                product.category = cat
                if price_val > 0 and product.price == 0:
                    product.price = price_val
                product.save()
                updated_count += 1

            var_obj, _ = ProductVariant.objects.get_or_create(
                product=product,
                name=variant_name,
                defaults={'stock': stock_val, 'seller_sku': seller_sku_val}
            )
            var_obj.stock = stock_val
            if seller_sku_val:
                var_obj.seller_sku = seller_sku_val
            var_obj.save()
            product.sync_variants()

    messages.success(request, f'Successfully imported {created_count + updated_count} items ({created_count} added, {updated_count} updated). {skipped_count} skipped.')
    return redirect('inventory')


@login_required
def download_sample_template(request):
    response = HttpResponse(content_type='text/csv')
    response['Content-Disposition'] = 'attachment; filename="sample_inventory_template.csv"'
    writer = csv.writer(response)
    writer.writerow([
        'Master Code', 'Name', 'Brand Name', 'POS App Name', 'Seller SKU',
        'Cost', 'Update Time', 'Branch', 'Stock In Hand', 'Total', 'Active'
    ])
    writer.writerow([
        '8858842063187', 'Baby Bright Philippines Lip & Cheek Matte Tint 2.4G___DRY LEAF',
        'Baby Bright', 'Baby Bright Philippines Lip & Cheek Matte Tint 2.4G___DRY LEAF',
        '8858842063187', '149.00', '2026-11-16 15:10:52', 'SHOPEE & LAZADA QS', '191', '190', 'Yes'
    ])
    writer.writerow([
        '8858842044674', 'Baby Bright Philippines White Sun Cooling Body Lotion SPF50 PA+++ 160ml',
        'Baby Bright', 'Baby Bright Philippines White Sun Cooling Body Lotion SPF50 PA+++ 160ml',
        '8858842044674', '189.00', '2026-11-11 11:47:33', 'SHOPEE & LAZADA QS', '218', '218', 'Yes'
    ])
    return response


@login_required
def barcode_lookup(request, barcode):
    code = barcode.strip()
    matched_variant_by_sku = ProductVariant.objects.select_related('product').filter(seller_sku__iexact=code).first()
    if matched_variant_by_sku:
        product = matched_variant_by_sku.product
    else:
        product = Product.objects.filter(barcode__iexact=code).first()
        if not product:
            product = Product.objects.filter(Q(barcode__icontains=code) | Q(name__icontains=code)).first()

    if product:
        variants = [{'id': v.id, 'name': v.name, 'seller_sku': v.seller_sku, 'stock': v.stock} for v in product.variants.all()]
        if matched_variant_by_sku:
            default_variant = matched_variant_by_sku.name
            variant_stock = matched_variant_by_sku.stock
        else:
            default_variant = product.variant or (variants[0]['name'] if variants else 'Standard')
            if product.has_variants and variants:
                matched_var = next((v for v in variants if v['name'] == default_variant), variants[0])
                variant_stock = matched_var['stock']
            else:
                variant_stock = product.quantity

        return JsonResponse({
            'found': True,
            'id': product.id,
            'barcode': product.barcode,
            'name': product.name,
            'variant': default_variant,
            'variants': variants,
            'price': float(product.selling_price),
            'display_image': product.display_image,
            'stock': variant_stock,
            'total_stock': product.total_stock,
        })
    return JsonResponse({'found': False, 'error': f'Product with barcode / Seller SKU "{code}" not found.'})


@login_required
def realtime_sales_api(request):
    total_sales_revenue = Sale.objects.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    total_units_sold = Sale.objects.aggregate(total=Sum('quantity_sold'))['total'] or 0
    return JsonResponse({
        'total_sales_revenue': f"{total_sales_revenue:.2f}",
        'total_units_sold': total_units_sold,
    })


@login_required
def stock_adjustment_view(request):
    if request.method == 'POST':
        product_id = request.POST.get('product_id', '').strip()
        variant_id = request.POST.get('variant_id', '').strip()
        adjustment_type = request.POST.get('adjustment_type', 'add').strip().lower()
        reason = request.POST.get('reason', 'restock').strip().lower()
        quantity_raw = request.POST.get('quantity', '').strip()
        notes = request.POST.get('notes', '').strip()

        valid_types = {k for k, _ in StockAdjustment.ADJUSTMENT_TYPE_CHOICES}
        valid_reasons = {k for k, _ in StockAdjustment.REASON_CHOICES}
        if adjustment_type not in valid_types:
            adjustment_type = 'add'
        if reason not in valid_reasons:
            reason = 'other'

        try:
            qty_val = int(quantity_raw)
        except (ValueError, TypeError):
            qty_val = -1

        if not product_id:
            messages.error(request, 'Please select a product to adjust.')
            return redirect('stock_adjustment')

        if adjustment_type in ('add', 'deduct') and qty_val <= 0:
            messages.error(request, 'Quantity must be a positive number greater than 0.')
            return redirect('stock_adjustment')
        if adjustment_type == 'set' and qty_val < 0:
            messages.error(request, 'Exact stock count must be 0 or greater.')
            return redirect('stock_adjustment')

        product = get_object_or_404(Product, pk=product_id)

        with transaction.atomic():
            variant_obj = None
            if product.has_variants and product.variants.exists():
                if not variant_id:
                    messages.error(request, 'Please select a product variant to adjust.')
                    return redirect('stock_adjustment')
                variant_obj = get_object_or_404(ProductVariant, pk=variant_id, product=product)
                prev_stock = variant_obj.stock
                v_name = variant_obj.name
            else:
                prev_stock = product.quantity
                v_name = 'Standard'

            if adjustment_type == 'add':
                new_stock = prev_stock + qty_val
                delta = qty_val
            elif adjustment_type == 'deduct':
                if qty_val > prev_stock:
                    messages.error(
                        request,
                        f'Cannot deduct {qty_val} pcs from "{product.name} ({v_name})" — only {prev_stock} pcs in stock.'
                    )
                    return redirect('stock_adjustment')
                new_stock = prev_stock - qty_val
                delta = -qty_val
            else:
                new_stock = qty_val
                delta = new_stock - prev_stock

            if variant_obj is not None:
                variant_obj.stock = new_stock
                variant_obj.save()
                product.sync_variants()
            else:
                product.quantity = new_stock
                product.save(update_fields=['quantity', 'updated_at'])

            StockAdjustment.objects.create(
                product=product,
                variant=variant_obj,
                variant_name=v_name,
                adjustment_type=adjustment_type,
                reason=reason,
                previous_stock=prev_stock,
                quantity_change=delta,
                new_stock=new_stock,
                notes=notes,
                adjusted_by=request.user.username if request.user.is_authenticated else 'system',
            )

        sign = '+' if delta > 0 else ''
        messages.success(
            request,
            f'Stock adjusted for "{product.name}" ({v_name}): {prev_stock} -> {new_stock} ({sign}{delta} pcs).'
        )
        return redirect('stock_adjustment')

    # GET: filters, KPIs, products data, history pagination
    search_query = request.GET.get('q', '').strip()
    type_filter = request.GET.get('type', 'all').strip().lower()
    reason_filter = request.GET.get('reason', 'all').strip().lower()
    page_number = request.GET.get('page', 1)

    qs = StockAdjustment.objects.select_related('product', 'variant').all()
    if type_filter and type_filter != 'all':
        qs = qs.filter(adjustment_type=type_filter)
    if reason_filter and reason_filter != 'all':
        qs = qs.filter(reason=reason_filter)
    if search_query:
        qs = qs.filter(
            Q(product__name__icontains=search_query) |
            Q(product__barcode__icontains=search_query) |
            Q(variant_name__icontains=search_query) |
            Q(notes__icontains=search_query) |
            Q(adjusted_by__icontains=search_query)
        )

    all_adj = StockAdjustment.objects.all()
    today = timezone.now().date()
    total_adjustments = all_adj.count()
    today_adjustments = all_adj.filter(created_at__date=today).count()
    total_added = all_adj.filter(quantity_change__gt=0).aggregate(total=Sum('quantity_change'))['total'] or 0
    total_deducted_raw = all_adj.filter(quantity_change__lt=0).aggregate(total=Sum('quantity_change'))['total'] or 0
    total_deducted = abs(total_deducted_raw)

    paginator = Paginator(qs, 12)
    page_obj = paginator.get_page(page_number)

    products_qs = Product.objects.prefetch_related('variants').all()
    products_payload = []
    for p in products_qs:
        v_list = [
            {'id': v.id, 'name': v.name, 'seller_sku': v.seller_sku, 'stock': v.stock}
            for v in p.variants.all()
        ]
        products_payload.append({
            'id': p.id,
            'name': p.name,
            'barcode': p.barcode,
            'category': p.category_display,
            'has_variants': p.has_variants and len(v_list) > 0,
            'quantity': p.quantity,
            'variants': v_list,
        })

    reasons_payload = [
        {'value': val, 'label': label, 'search': f'{label} {val}'.lower()}
        for val, label in StockAdjustment.REASON_CHOICES
    ]

    return render(request, 'Pages/StockAdjustment.html', {
        'page_title': 'Stock Adjustment',
        'current_page': 'stock_adjustment',
        'adjustments': page_obj,
        'page_obj': page_obj,
        'products': products_qs,
        'products_json': json.dumps(products_payload),
        'reasons_json': json.dumps(reasons_payload),
        'reason_choices': StockAdjustment.REASON_CHOICES,
        'type_choices': StockAdjustment.ADJUSTMENT_TYPE_CHOICES,
        'search_query': search_query,
        'type_filter': type_filter,
        'reason_filter': reason_filter,
        'total_adjustments': total_adjustments,
        'today_adjustments': today_adjustments,
        'total_added': total_added,
        'total_deducted': total_deducted,
    })


@login_required
def export_adjustments_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    filename = f"stock_adjustments_{timezone.now().strftime('%Y%m%d_%H%M%S')}.csv"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'

    writer = csv.writer(response)
    writer.writerow([
        'Date & Time', 'Product', 'Variant', 'Adjustment Type',
        'Previous Stock', 'Change', 'New Stock', 'Reason', 'Adjusted By', 'Notes'
    ])

    for adj in StockAdjustment.objects.select_related('product').all():
        sign = '+' if adj.quantity_change > 0 else ''
        writer.writerow([
            adj.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            adj.product.name,
            adj.variant_name,
            adj.get_adjustment_type_display(),
            adj.previous_stock,
            f"{sign}{adj.quantity_change}",
            adj.new_stock,
            adj.get_reason_display(),
            adj.adjusted_by,
            adj.notes,
        ])
    return response
