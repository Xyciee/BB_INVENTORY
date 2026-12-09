import csv
import io
import json
import re
import uuid
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import pandas as pd
from django.contrib import messages
from django.core.paginator import Paginator
from django.db import transaction
from django.http import JsonResponse, HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.db.models import Sum, Q, Count, Avg, Max, Min
from django.utils import timezone
from django.utils.text import slugify
from .models import Product, ProductVariant, Sale, SalesOrder, Category, DeletedProductLog, InventoryHistory


def detect_category(name):
    cleaned = re.sub(r'(?i)\b(baby\s+bright(\s+philippines)?)\b', '', name).lower()
    if any(k in cleaned for k in ['body', 'scrub', 'lotion', 'bath', 'cleanser', 'peeling']):
        return 'bath_and_body'
    elif any(k in cleaned for k in ['mist', 'spray', 'perfume']):
        return 'fragrance'
    elif any(k in cleaned for k in ['eyeliner', 'eye lighter', 'lashbrow', 'brow', 'eye palette', 'eye set', 'cornflower', 'eyes']):
        return 'eyes'
    elif any(k in cleaned for k in ['lip', 'tint', 'gloss', 'jelly']):
        return 'lips'
    elif any(k in cleaned for k in ['bb cream', 'powder', 'cushion', 'serum', 'foundation', 'blush', 'mask', 'facial', 'booster', 'gluta', 'aha']):
        return 'face'
    return 'lips'


LIPS_PRODUCTS = [
    {
        'barcode': 'BB-LIPS-001',
        'name': 'Lip & Cheek Matte Tint',
        'category': 'lips',
        'variant': '#01 Peach Me, #03 Deep Sea Coral, #05 Just Peach, #13 Goji',
        'price': Decimal('149.00'),
        'quantity': 40,
    },
    {
        'barcode': 'BB-LIPS-002',
        'name': 'Plump Rejulight',
        'category': 'lips',
        'variant': '#01 Rosy Glow, #02 Coral Plump, #03 Berry Shine',
        'price': Decimal('199.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-LIPS-003',
        'name': 'Gelato Icy Tint',
        'category': 'lips',
        'variant': '#01 Strawberry Sorbet, #02 Peach Gelato, #03 Cherry Ice',
        'price': Decimal('159.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-LIPS-004',
        'name': 'Rejulight Jelly Lip Tint',
        'category': 'lips',
        'variant': '#01 Pink Jelly, #02 Apricot Jelly, #03 Ruby Jelly',
        'price': Decimal('179.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-LIPS-005',
        'name': 'Morning C Color Lip Mask',
        'category': 'lips',
        'variant': '#01 Yuzu Orange, #02 Pink Grapefruit, #03 Sweet Berry',
        'price': Decimal('149.00'),
        'quantity': 25,
    },
    {
        'barcode': 'BB-LIPS-006',
        'name': 'Barrier Matte Lip Click',
        'category': 'lips',
        'variant': '#01 Nude Rose, #02 Brick Terracotta, #03 Velvet Mauve',
        'price': Decimal('189.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-LIPS-007',
        'name': 'Sweet Cafe Shiny Tint',
        'category': 'lips',
        'variant': 'Brown Sugar, Milk Tea, Rose Tea, Peach Tea',
        'price': Decimal('89.00'),
        'quantity': 50,
    },
    {
        'barcode': 'BB-LIPS-008',
        'name': '8 Glasses Water Gloss',
        'category': 'lips',
        'variant': '#01 Crystal Dew, #02 Honey Water, #03 Rose Water',
        'price': Decimal('159.00'),
        'quantity': 40,
    },
]

FACE_PRODUCTS = [
    {
        'barcode': 'BB-FACE-001',
        'name': 'Aha & Gluta Whitening Facial Foam',
        'category': 'face',
        'variant': '120g Tube, 50g Travel',
        'price': Decimal('149.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-FACE-002',
        'name': 'Exowhite Cushion Blush',
        'category': 'face',
        'variant': '#01 Coral Peach, #02 Rosy Pink, #03 Berry Flush',
        'price': Decimal('199.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-FACE-003',
        'name': 'Cica Oil Control Filter Powder',
        'category': 'face',
        'variant': '#01 Natural Green, #02 Translucent Matte',
        'price': Decimal('169.00'),
        'quantity': 40,
    },
    {
        'barcode': 'BB-FACE-004',
        'name': 'Sakura Glow Tone Up Fairy Powder',
        'category': 'face',
        'variant': 'Sakura Pink, Pearl Shimmer',
        'price': Decimal('159.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-FACE-005',
        'name': 'Booster Mask',
        'category': 'face',
        'variant': 'Brightening, Hydrating, Pore Care, Acne Clear',
        'price': Decimal('59.00'),
        'quantity': 60,
    },
    {
        'barcode': 'BB-FACE-006',
        'name': 'Watermelon & Tomato Matte Bb Cream (Tube)',
        'category': 'face',
        'variant': '#21 Light Beige, #23 Natural Beige',
        'price': Decimal('189.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-FACE-007',
        'name': 'Watermelon & Tomato Matte Bb Cream (Sachet)',
        'category': 'face',
        'variant': '#21 Light Beige, #23 Natural Beige',
        'price': Decimal('49.00'),
        'quantity': 80,
    },
    {
        'barcode': 'BB-FACE-008',
        'name': 'High C Serum Foundation Spf50+ Pa++',
        'category': 'face',
        'variant': '#21 Warm Ivory, #23 Natural Beige, #25 Honey Sand',
        'price': Decimal('229.00'),
        'quantity': 28,
    },
    {
        'barcode': 'BB-FACE-009',
        'name': 'Exowhite 8 Hya Booster',
        'category': 'face',
        'variant': '30ml Serum, 15ml Mini',
        'price': Decimal('249.00'),
        'quantity': 25,
    },
    {
        'barcode': 'BB-FACE-010',
        'name': 'Body Sleeping Mask',
        'category': 'face',
        'variant': 'Lemon Vit C, White Pear, Mixed Berry',
        'price': Decimal('179.00'),
        'quantity': 30,
    },
]

EYES_PRODUCTS = [
    {
        'barcode': 'BB-EYES-001',
        'name': 'Trio Slim Lashbrow Cara & Eyeliner',
        'category': 'eyes',
        'variant': '#01 Jet Black, #02 Natural Brown',
        'price': Decimal('199.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-EYES-002',
        'name': 'Corn Flower Eyeliner & Remover',
        'category': 'eyes',
        'variant': '#01 Deep Black, #02 Espresso Brown',
        'price': Decimal('169.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-EYES-003',
        'name': 'Rosy Rose Eyeliner & Eyelighter',
        'category': 'eyes',
        'variant': '#01 Rose Gold, #02 Champagne Shimmer, #03 Peach Pearl',
        'price': Decimal('179.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-EYES-004',
        'name': 'Ginger 3 In 1 Tiny Brow',
        'category': 'eyes',
        'variant': '#01 Caramel Brown, #02 Dark Brown, #03 Ash Brown',
        'price': Decimal('159.00'),
        'quantity': 40,
    },
    {
        'barcode': 'BB-EYES-005',
        'name': 'Eye Palette',
        'category': 'eyes',
        'variant': '#01 Sunset Coral, #02 Rose Quartz, #03 Warm Mocha',
        'price': Decimal('229.00'),
        'quantity': 25,
    },
]

BATH_AND_BODY_PRODUCTS = [
    {
        'barcode': 'BB-BODY-001',
        'name': 'Apple Honey Peeling Gel',
        'category': 'bath_and_body',
        'variant': '150ml Tube, 50ml Pouch',
        'price': Decimal('159.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-BODY-002',
        'name': 'Yuzu Lemon Peeling Gel',
        'category': 'bath_and_body',
        'variant': '150ml Tube, 50ml Pouch',
        'price': Decimal('159.00'),
        'quantity': 30,
    },
    {
        'barcode': 'BB-BODY-003',
        'name': 'Moist Sun Cooling Body Lotion',
        'category': 'bath_and_body',
        'variant': '200ml Pump, 100ml Tube',
        'price': Decimal('189.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-BODY-004',
        'name': 'White Sun Cooling Body Lotion',
        'category': 'bath_and_body',
        'variant': '200ml Pump, 100ml Tube',
        'price': Decimal('189.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-BODY-005',
        'name': 'Vit C & Yuzu Body Scrub',
        'category': 'bath_and_body',
        'variant': '250g Jar, 100g Pouch',
        'price': Decimal('179.00'),
        'quantity': 28,
    },
    {
        'barcode': 'BB-BODY-006',
        'name': 'Milk And Lemon Body Bath Scrub',
        'category': 'bath_and_body',
        'variant': '250g Jar, 100g Pouch',
        'price': Decimal('179.00'),
        'quantity': 28,
    },
    {
        'barcode': 'BB-BODY-007',
        'name': 'Body Cleanser',
        'category': 'bath_and_body',
        'variant': 'Sweet Peony, Mixed Berry, Fresh Yuzu',
        'price': Decimal('199.00'),
        'quantity': 40,
    },
]

FRAGRANCE_PRODUCTS = [
    {
        'barcode': 'BB-FRAG-001',
        'name': 'Fresh Spray',
        'category': 'fragrance',
        'variant': '20ml Pocket Spray, 50ml Bottle',
        'price': Decimal('129.00'),
        'quantity': 35,
    },
    {
        'barcode': 'BB-FRAG-002',
        'name': 'Body Mist',
        'category': 'fragrance',
        'variant': 'Sweet Peony, Secret Love, Pure Vanilla, Floral Bloom',
        'price': Decimal('179.00'),
        'quantity': 30,
    },
]


def _ensure_catalog_products():
    # Disabled: do not automatically re-insert dummy data.
    pass


def _get_filtered_products(request, per_page=8):
    category = request.GET.get('category', 'all').strip().lower()
    search_query = request.GET.get('q', '').strip()
    page_number = request.GET.get('page', 1)

    qs = Product.objects.prefetch_related('variants').all()
    if category and category != 'all':
        qs = qs.filter(category=category)
    if search_query:
        qs = qs.filter(
            Q(name__icontains=search_query) |
            Q(variant__icontains=search_query) |
            Q(barcode__icontains=search_query)
        )

    paginator = Paginator(qs, per_page)
    page_obj = paginator.get_page(page_number)
    return page_obj, qs, category, search_query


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


def analytics_dashboard_view(request):
    period = request.GET.get('period', '30d').strip().lower()
    daily_payment = request.GET.get('daily_payment', 'all').strip().lower()
    valid_payments = {'all': 'All Payments', 'cash': 'Cash', 'gcash': 'GCash', 'maya': 'Maya', 'card': 'Card'}
    if daily_payment not in valid_payments:
        daily_payment = 'all'
    daily_payment_label = valid_payments[daily_payment]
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
    orders_total_items = orders_qs.aggregate(total=Sum('total_items'))['total'] or 0
    sales_units_sold = sales_qs.aggregate(total=Sum('quantity_sold'))['total'] or 0
    total_units_sold = max(orders_total_items, sales_units_sold)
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

    # 4. Category Performance
    categories = Category.objects.all()
    category_labels = []
    category_revenue = []
    category_units = []
    for cat in categories:
        cat_sales = sales_qs.filter(product__category=cat.slug)
        cat_rev = cat_sales.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
        cat_qty = cat_sales.aggregate(total=Sum('quantity_sold'))['total'] or 0
        category_labels.append(cat.name)
        category_revenue.append(float(cat_rev))
        category_units.append(cat_qty)

    # 5. Full Product Sales & Stock Summary (All Sold Products in Period)
    sold_products_qs = (
        sales_qs.values('product__id', 'product__name', 'product__barcode', 'product__category', 'product__price', 'product_name', 'product_barcode')
        .annotate(
            units_sold=Sum('quantity_sold'),
            revenue=Sum('total_amount'),
            transactions=Count('id')
        )
        .order_by('-revenue', '-units_sold')
    )
    sold_product_ids = [item['product__id'] for item in sold_products_qs if item['product__id'] is not None]
    products_map = Product.objects.prefetch_related('variants').in_bulk(sold_product_ids)

    product_sales_summary = []
    sold_summary_total_units = 0
    sold_summary_total_stocks = 0
    sold_summary_total_sales = Decimal('0.00')

    for item in sold_products_qs:
        prod_obj = products_map.get(item['product__id']) if item['product__id'] else None
        is_deleted = prod_obj is None
        stock = prod_obj.total_stock if prod_obj else 0
        img = prod_obj.display_image if prod_obj else ''
        cat_display = prod_obj.category_display if prod_obj else 'Removed from Inventory'
        units_sold = item['units_sold'] or 0
        revenue_val = item['revenue'] or Decimal('0.00')
        unit_price = prod_obj.selling_price if prod_obj else (revenue_val / units_sold if units_sold > 0 else Decimal('0.00'))
        prod_name = item['product__name'] or item['product_name'] or 'Deleted Product'
        prod_barcode = item['product__barcode'] or item['product_barcode'] or 'N/A'

        sold_summary_total_units += units_sold
        sold_summary_total_stocks += stock
        sold_summary_total_sales += revenue_val

        product_sales_summary.append({
            'id': item['product__id'],
            'name': prod_name,
            'barcode': prod_barcode,
            'category': cat_display,
            'units_sold': units_sold,
            'transactions': item['transactions'] or 0,
            'revenue': float(revenue_val),
            'price': float(unit_price),
            'current_stock': stock,
            'image': img,
            'is_deleted': is_deleted,
        })

    # Reconcile any historical order revenue whose product line items were previously deleted
    unlinked_sales_amount = total_revenue - sold_summary_total_sales
    unlinked_units_sold = max(0, orders_total_items - sold_summary_total_units)
    unlinked_orders_detail = []
    if unlinked_sales_amount > Decimal('0.00') or unlinked_units_sold > 0:
        for ord_obj in orders_qs.prefetch_related('items').all():
            items_sum = sum((itm.total_amount for itm in ord_obj.items.all()), Decimal('0.00'))
            items_qty = sum((itm.quantity_sold for itm in ord_obj.items.all()), 0)
            diff_amt = ord_obj.total_amount - items_sum
            diff_qty = max(0, ord_obj.total_items - items_qty)
            if diff_amt > Decimal('0.00') or diff_qty > 0:
                unlinked_orders_detail.append({
                    'order_number': ord_obj.order_number,
                    'customer_name': ord_obj.customer_name or 'Walk-in Customer',
                    'created_at': ord_obj.created_at,
                    'missing_qty': diff_qty,
                    'missing_amount': float(diff_amt),
                })

        avg_unlinked_price = (unlinked_sales_amount / unlinked_units_sold) if unlinked_units_sold > 0 else Decimal('0.00')
        product_sales_summary.append({
            'id': None,
            'name': 'Previously Deleted Product(s)',
            'barcode': 'REMOVED',
            'category': 'Removed from Inventory',
            'units_sold': unlinked_units_sold,
            'transactions': len(unlinked_orders_detail),
            'revenue': float(unlinked_sales_amount),
            'price': float(avg_unlinked_price),
            'current_stock': 0,
            'image': '',
            'is_deleted': True,
        })
        sold_summary_total_units += unlinked_units_sold
        sold_summary_total_sales += unlinked_sales_amount

    deleted_products_log = DeletedProductLog.objects.all()

    # 5b. Daily Sales Summary (Grouped by Day with Per-Product Breakdown)
    daily_orders_qs = orders_qs
    if daily_payment != 'all':
        daily_orders_qs = daily_orders_qs.filter(payment_method__iexact=daily_payment)

    daily_map = {}
    for ord_obj in daily_orders_qs.prefetch_related('items__product').order_by('-created_at'):
        day = ord_obj.created_at.date()
        if day not in daily_map:
            daily_map[day] = {
                'date': day,
                'date_iso': day.strftime('%Y-%m-%d'),
                'date_label': day.strftime('%a, %b %d, %Y'),
                'orders_count': 0,
                'total_units': 0,
                'total_sales': Decimal('0.00'),
                'products_map': {},
            }
        bucket = daily_map[day]
        bucket['orders_count'] += 1
        bucket['total_units'] += ord_obj.total_items
        bucket['total_sales'] += ord_obj.total_amount

        ord_items_sum = Decimal('0.00')
        ord_items_qty = 0
        for itm in ord_obj.items.all():
            ord_items_sum += itm.total_amount
            ord_items_qty += itm.quantity_sold
            prod_name = itm.display_product_name
            prod_barcode = (itm.product.barcode if itm.product else itm.product_barcode) or 'N/A'
            p_key = f"id:{itm.product_id}" if itm.product_id else f"del:{prod_name}:{prod_barcode}"
            if p_key not in bucket['products_map']:
                bucket['products_map'][p_key] = {
                    'name': prod_name,
                    'barcode': prod_barcode,
                    'unit_price': float(itm.unit_price),
                    'qty': 0,
                    'sales': Decimal('0.00'),
                    'is_deleted': itm.product_id is None,
                }
            bucket['products_map'][p_key]['qty'] += itm.quantity_sold
            bucket['products_map'][p_key]['sales'] += itm.total_amount

        diff_amt = ord_obj.total_amount - ord_items_sum
        diff_qty = max(0, ord_obj.total_items - ord_items_qty)
        if diff_amt > Decimal('0.00') or diff_qty > 0:
            p_key = '__previously_deleted__'
            if p_key not in bucket['products_map']:
                bucket['products_map'][p_key] = {
                    'name': 'Previously Deleted Product(s)',
                    'barcode': 'REMOVED',
                    'unit_price': float(diff_amt / diff_qty) if diff_qty > 0 else 0.0,
                    'qty': 0,
                    'sales': Decimal('0.00'),
                    'is_deleted': True,
                }
            bucket['products_map'][p_key]['qty'] += diff_qty
            bucket['products_map'][p_key]['sales'] += diff_amt

    daily_sales_summary = []
    daily_summary_total_orders = 0
    daily_summary_total_units = 0
    daily_summary_total_sales = Decimal('0.00')

    for day in sorted(daily_map.keys(), reverse=True):
        bucket = daily_map[day]
        products_list = []
        for p_entry in bucket['products_map'].values():
            qty_val = p_entry['qty']
            sales_val = p_entry['sales']
            products_list.append({
                'name': p_entry['name'],
                'barcode': p_entry['barcode'],
                'unit_price': float(sales_val / qty_val) if qty_val > 0 else p_entry['unit_price'],
                'qty': qty_val,
                'sales': float(sales_val),
                'is_deleted': p_entry['is_deleted'],
            })
        products_list.sort(key=lambda x: (x['sales'], x['qty']), reverse=True)

        daily_summary_total_orders += bucket['orders_count']
        daily_summary_total_units += bucket['total_units']
        daily_summary_total_sales += bucket['total_sales']

        daily_sales_summary.append({
            'date': bucket['date'],
            'date_iso': bucket['date_iso'],
            'date_label': bucket['date_label'],
            'orders_count': bucket['orders_count'],
            'unique_products_count': len(products_list),
            'total_units': bucket['total_units'],
            'total_sales': float(bucket['total_sales']),
            'products': products_list,
        })

    # Top 6 Best-Selling Products Ranking (sorted by units sold)
    top_products = sorted(
        [p for p in product_sales_summary if not p['is_deleted']],
        key=lambda x: (x['units_sold'], x['revenue']),
        reverse=True
    )[:6]

    # 6. Inventory Health & Low Stock Risk
    all_products = list(Product.objects.prefetch_related('variants').all())
    out_of_stock_count = sum(1 for p in all_products if p.total_stock <= 0)
    low_stock_count = sum(1 for p in all_products if 0 < p.total_stock <= 5)
    healthy_stock_count = sum(1 for p in all_products if p.total_stock > 5)
    total_inventory_items = len(all_products)
    total_inventory_stock_all = sum(p.total_stock for p in all_products)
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
        # Chart serialized data
        'trend_labels_json': json.dumps(trend_labels),
        'trend_values_json': json.dumps(trend_values),
        'trend_chart_title': trend_chart_title,
        'payment_labels_json': json.dumps(payment_labels),
        'payment_revenue_json': json.dumps(payment_revenue),
        'payment_counts_json': json.dumps(payment_counts),
        'category_labels_json': json.dumps(category_labels),
        'category_revenue_json': json.dumps(category_revenue),
        'category_units_json': json.dumps(category_units),
        'top_products': top_products,
        'product_sales_summary': product_sales_summary,
        'sold_summary_product_count': len(product_sales_summary),
        'sold_summary_total_units': sold_summary_total_units,
        'sold_summary_total_stocks': sold_summary_total_stocks,
        'sold_summary_total_sales': sold_summary_total_sales,
        'total_inventory_stock_all': total_inventory_stock_all,
        'deleted_products_log': deleted_products_log,
        'unlinked_orders_detail': unlinked_orders_detail,
        'unlinked_units_sold': unlinked_units_sold,
        'unlinked_sales_amount': unlinked_sales_amount,
        'daily_sales_summary': daily_sales_summary,
        'daily_payment': daily_payment,
        'daily_payment_label': daily_payment_label,
        'daily_summary_total_days': len(daily_sales_summary),
        'daily_summary_total_orders': daily_summary_total_orders,
        'daily_summary_total_units': daily_summary_total_units,
        'daily_summary_total_sales': daily_summary_total_sales,
        'out_of_stock_count': out_of_stock_count,
        'low_stock_count': low_stock_count,
        'healthy_stock_count': healthy_stock_count,
        'total_inventory_items': total_inventory_items,
        'stock_risk_items': stock_risk_items,
    })


def inventory_view(request):
    error = None

    if request.method == 'POST':
        product_id = request.POST.get('product_id', '').strip()
        barcode = request.POST.get('barcode', '').strip()
        name = request.POST.get('name', '').strip()
        category = request.POST.get('category', 'lips').strip().lower()
        price_raw = request.POST.get('price', '0').strip()
        uploaded_image = request.FILES.get('image')

        variant_names = request.POST.getlist('variant_name[]')
        variant_stocks = request.POST.getlist('variant_stock[]')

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
        for v_name, v_stock in zip(variant_names, variant_stocks):
            v_name_clean = v_name.strip()
            if not v_name_clean:
                continue
            try:
                s_val = max(0, int(v_stock or 0))
            except ValueError:
                s_val = 0
            cleaned_variants.append((v_name_clean, s_val))

        if not cleaned_variants:
            cleaned_variants = [('Standard', 1)]

        total_qty = sum(s for _, s in cleaned_variants)
        variant_summary_str = ', '.join(v for v, _ in cleaned_variants)

        if not error:
            if product_id:
                product = get_object_or_404(Product, pk=product_id)
                old_stock = product.total_stock
                product.barcode = barcode
                product.name = name
                product.category = category
                product.variant = variant_summary_str
                product.quantity = total_qty
                product.price = price
                if uploaded_image:
                    product.image = uploaded_image
                product.save()
                is_newly_created = False
            else:
                existing_prod = Product.objects.filter(barcode=barcode).first()
                old_stock = existing_prod.total_stock if existing_prod else 0
                defaults = {
                    'name': name,
                    'category': category,
                    'variant': variant_summary_str,
                    'quantity': total_qty,
                    'price': price,
                }
                product, is_newly_created = Product.objects.update_or_create(
                    barcode=barcode,
                    defaults=defaults,
                )
                if uploaded_image:
                    product.image = uploaded_image
                    product.save()

            product.variants.all().delete()
            for v_name_clean, s_val in cleaned_variants:
                ProductVariant.objects.create(
                    product=product,
                    name=v_name_clean,
                    stock=s_val,
                )

            if is_newly_created:
                InventoryHistory.objects.create(
                    product=product,
                    action='ADDED',
                    barcode=product.barcode,
                    product_name=product.name,
                    category=product.category_display,
                    variant_summary=variant_summary_str,
                    quantity_added=total_qty,
                    previous_stock=0,
                    new_stock=total_qty,
                    price=product.selling_price,
                    notes='Added via Inventory form',
                )
            elif total_qty > old_stock:
                InventoryHistory.objects.create(
                    product=product,
                    action='RESTOCKED',
                    barcode=product.barcode,
                    product_name=product.name,
                    category=product.category_display,
                    variant_summary=variant_summary_str,
                    quantity_added=total_qty - old_stock,
                    previous_stock=old_stock,
                    new_stock=total_qty,
                    price=product.selling_price,
                    notes='Stock increased via Edit Product',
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


def sales_view(request):
    search_query = request.GET.get('q', '').strip()
    date_mode = request.GET.get('date_mode', '').strip().lower()
    single_date = request.GET.get('single_date', '').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    month_filter = request.GET.get('month_filter', '').strip()
    custom_days_str = request.GET.get('custom_days', '').strip()
    legacy_date = request.GET.get('date', '').strip().lower()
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

    # Support legacy ?date=... params if used
    if not date_mode and legacy_date and legacy_date != 'all':
        if legacy_date == 'today':
            date_mode = 'day'
            single_date = today.strftime('%Y-%m-%d')
        elif legacy_date == 'yesterday':
            date_mode = 'day'
            single_date = (today - timezone.timedelta(days=1)).strftime('%Y-%m-%d')
        elif legacy_date == 'this_week':
            date_mode = 'range'
            start_date_str = (today - timezone.timedelta(days=today.weekday())).strftime('%Y-%m-%d')
            end_date_str = today.strftime('%Y-%m-%d')
        elif legacy_date == 'this_month':
            date_mode = 'month'
            month_filter = today.strftime('%Y-%m')

    if date_mode not in ('all', 'day', 'range', 'month', 'custom_days'):
        date_mode = 'all'

    date_filter_label = 'All Dates'
    has_date_filter = False

    if date_mode == 'day' and single_date:
        try:
            parsed_day = datetime.strptime(single_date, '%Y-%m-%d').date()
            qs = qs.filter(created_at__date=parsed_day)
            date_filter_label = parsed_day.strftime('%b %d, %Y')
            has_date_filter = True
        except ValueError:
            date_mode = 'all'
    elif date_mode == 'range' and (start_date_str or end_date_str):
        parsed_start = None
        parsed_end = None
        try:
            if start_date_str:
                parsed_start = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            if end_date_str:
                parsed_end = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            parsed_start = None
            parsed_end = None

        if parsed_start and parsed_end and parsed_start > parsed_end:
            parsed_start, parsed_end = parsed_end, parsed_start
            start_date_str = parsed_start.strftime('%Y-%m-%d')
            end_date_str = parsed_end.strftime('%Y-%m-%d')

        if parsed_start:
            qs = qs.filter(created_at__date__gte=parsed_start)
        if parsed_end:
            qs = qs.filter(created_at__date__lte=parsed_end)

        if parsed_start and parsed_end:
            date_filter_label = f"{parsed_start.strftime('%b %d')} – {parsed_end.strftime('%b %d, %Y')}"
            has_date_filter = True
        elif parsed_start:
            date_filter_label = f"From {parsed_start.strftime('%b %d, %Y')}"
            has_date_filter = True
        elif parsed_end:
            date_filter_label = f"Until {parsed_end.strftime('%b %d, %Y')}"
            has_date_filter = True
        else:
            date_mode = 'all'
    elif date_mode == 'month' and month_filter:
        try:
            parsed_month = datetime.strptime(month_filter, '%Y-%m')
            qs = qs.filter(created_at__year=parsed_month.year, created_at__month=parsed_month.month)
            date_filter_label = parsed_month.strftime('%B %Y')
            has_date_filter = True
        except ValueError:
            date_mode = 'all'
    elif date_mode == 'custom_days' and custom_days_str:
        try:
            days_val = max(1, min(365, int(custom_days_str)))
            custom_days_str = str(days_val)
            cutoff_date = today - timezone.timedelta(days=days_val - 1)
            qs = qs.filter(created_at__date__gte=cutoff_date)
            date_filter_label = 'Today' if days_val == 1 else f'Last {days_val} Days'
            has_date_filter = True
        except ValueError:
            date_mode = 'all'
    else:
        date_mode = 'all'

    if payment_filter and payment_filter != 'all':
        qs = qs.filter(payment_method__iexact=payment_filter)

    if search_query:
        qs = qs.filter(
            Q(order_number__icontains=search_query) |
            Q(customer_name__icontains=search_query) |
            Q(items__product__name__icontains=search_query) |
            Q(items__variant_name__icontains=search_query)
        ).distinct()

    # Metrics (dynamically reflect active date, payment, and search filters)
    metrics_agg = qs.aggregate(
        total_rev=Sum('total_amount'),
        total_qty=Sum('total_items'),
    )
    total_revenue = metrics_agg['total_rev'] or Decimal('0.00')
    total_orders_count = qs.count()
    total_items_sold = metrics_agg['total_qty'] or 0
    avg_order_value = (total_revenue / total_orders_count) if total_orders_count > 0 else Decimal('0.00')

    today_orders_qs = SalesOrder.objects.filter(created_at__date=today)
    if payment_filter and payment_filter != 'all':
        today_orders_qs = today_orders_qs.filter(payment_method__iexact=payment_filter)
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
        'date_mode': date_mode,
        'single_date': single_date,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'month_filter': month_filter,
        'custom_days': custom_days_str,
        'date_filter_label': date_filter_label,
        'has_date_filter': has_date_filter,
        'payment_filter': payment_filter,
        'per_page': per_page,
        'total_revenue': total_revenue,
        'total_orders_count': total_orders_count,
        'total_items_sold': total_items_sold,
        'avg_order_value': avg_order_value,
        'today_revenue': today_revenue,
        'today_orders_count': today_orders_count,
    })


def void_sales_order(request, order_id):
    if request.method == 'POST':
        order = get_object_or_404(SalesOrder, pk=order_id)
        order_num = order.order_number
        with transaction.atomic():
            # Return sold items back to inventory stock
            for sale_item in order.items.select_related('product').all():
                prod = sale_item.product
                if not prod:
                    continue
                v_name = sale_item.variant_name
                var_obj = prod.variants.filter(name=v_name).first() if v_name else None
                if var_obj:
                    var_obj.stock += sale_item.quantity_sold
                    var_obj.save()
                    prod.quantity = sum(v.stock for v in prod.variants.all())
                    prod.save()
                else:
                    prod.quantity += sale_item.quantity_sold
                    prod.save()
            order.items.all().delete()
            order.delete()
        messages.success(request, f'Order #{order_num} was voided/deleted and inventory stocks were returned.')
    return redirect('sales')


def export_sales_csv(request):
    response = HttpResponse(content_type='text/csv; charset=utf-8')
    filename = f"sales_report_{timezone.now().strftime('%Y%m%d_%H%M%S')}.csv"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    # Write single UTF-8 BOM at start of file so Microsoft Excel renders Peso symbols properly
    response.write('\ufeff')

    orders_qs = SalesOrder.objects.prefetch_related('items__product').order_by('created_at', 'id')

    # Apply active Sales Records filters if passed via query string
    search_query = request.GET.get('q', '').strip()
    date_mode = request.GET.get('date_mode', '').strip().lower()
    single_date = request.GET.get('single_date', '').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    month_filter = request.GET.get('month_filter', '').strip()
    custom_days_str = request.GET.get('custom_days', '').strip()
    payment_filter = request.GET.get('payment', 'all').strip()
    today = timezone.now().date()

    if date_mode == 'day' and single_date:
        try:
            orders_qs = orders_qs.filter(created_at__date=datetime.strptime(single_date, '%Y-%m-%d').date())
        except ValueError:
            pass
    elif date_mode == 'range' and (start_date_str or end_date_str):
        try:
            p_start = datetime.strptime(start_date_str, '%Y-%m-%d').date() if start_date_str else None
            p_end = datetime.strptime(end_date_str, '%Y-%m-%d').date() if end_date_str else None
            if p_start and p_end and p_start > p_end:
                p_start, p_end = p_end, p_start
            if p_start:
                orders_qs = orders_qs.filter(created_at__date__gte=p_start)
            if p_end:
                orders_qs = orders_qs.filter(created_at__date__lte=p_end)
        except ValueError:
            pass
    elif date_mode == 'month' and month_filter:
        try:
            pm = datetime.strptime(month_filter, '%Y-%m')
            orders_qs = orders_qs.filter(created_at__year=pm.year, created_at__month=pm.month)
        except ValueError:
            pass
    elif date_mode == 'custom_days' and custom_days_str:
        try:
            days_val = max(1, min(365, int(custom_days_str)))
            orders_qs = orders_qs.filter(created_at__date__gte=today - timezone.timedelta(days=days_val - 1))
        except ValueError:
            pass

    if payment_filter and payment_filter != 'all':
        orders_qs = orders_qs.filter(payment_method__iexact=payment_filter)

    if search_query:
        orders_qs = orders_qs.filter(
            Q(order_number__icontains=search_query) |
            Q(customer_name__icontains=search_query) |
            Q(items__product__name__icontains=search_query) |
            Q(items__variant_name__icontains=search_query)
        ).distinct()

    orders_list = list(orders_qs)
    order_items_rows = []
    max_items = 1

    for o in orders_list:
        items_desc = []
        for itm in sorted(o.items.all(), key=lambda x: x.id):
            v_info = f" ({itm.variant_name})" if itm.variant_name and itm.variant_name != 'Standard' else ""
            items_desc.append(f"{itm.display_product_name}{v_info} x{itm.quantity_sold} @ \u20B1{itm.unit_price:.2f} = \u20B1{itm.total_amount:.2f}")
        if len(items_desc) > max_items:
            max_items = len(items_desc)
        order_items_rows.append((o, items_desc))

    writer = csv.writer(response)
    item_headers = [f'Item {i}' for i in range(1, max_items + 1)]
    writer.writerow([
        'Order Number', 'Date & Time', 'Customer Name', 'Payment Method',
        'Total Items', 'Total Amount (PHP)'
    ] + item_headers)

    for o, items_desc in order_items_rows:
        padded_items = items_desc + [''] * (max_items - len(items_desc))
        writer.writerow([
            o.order_number,
            o.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            o.customer_name,
            o.payment_method,
            o.total_items,
            f"{o.total_amount:.2f}",
        ] + padded_items)
    return response


def categories_view(request):
    search_query = request.GET.get('q', '').strip()

    if request.method == 'POST':
        name = request.POST.get('name', '').strip()
        icon = request.POST.get('icon', '✨').strip()
        description = request.POST.get('description', '').strip()
        custom_slug = request.POST.get('slug', '').strip()

        if not name:
            messages.error(request, 'Please enter a category name.')
            return redirect('categories')

        slug = slugify(custom_slug) if custom_slug else slugify(name)
        if not slug:
            slug = f"cat-{uuid.uuid4().hex[:6]}"

        if Category.objects.filter(Q(name__iexact=name) | Q(slug=slug)).exists():
            messages.error(request, f'A category with the name "{name}" or slug "{slug}" already exists.')
            return redirect('categories')

        cat = Category.objects.create(
            name=name,
            slug=slug,
            icon=icon or '✨',
            description=description,
        )
        messages.success(request, f'Category "{cat.name}" ({cat.icon}) was created successfully!')
        return redirect('categories')

    categories_qs = Category.objects.all().order_by('name')
    if search_query:
        categories_qs = categories_qs.filter(
            Q(name__icontains=search_query) |
            Q(slug__icontains=search_query) |
            Q(description__icontains=search_query)
        )

    category_data = []
    total_stock_all = 0

    for cat in categories_qs:
        p_count = cat.product_count
        stock_sum = cat.total_stock
        total_stock_all += stock_sum
        category_data.append({
            'category': cat,
            'product_count': p_count,
            'total_stock': stock_sum,
        })

    total_categories_count = Category.objects.count()
    total_products_count = Product.objects.count()

    top_category = None
    if category_data:
        top_category = max(category_data, key=lambda c: c['product_count'])

    return render(request, 'Pages/Categories.html', {
        'page_title': 'Category Management',
        'current_page': 'categories',
        'categories_list': category_data,
        'search_query': search_query,
        'total_categories_count': total_categories_count,
        'total_products_count': total_products_count,
        'total_stock_all': total_stock_all,
        'top_category': top_category,
    })


def edit_category(request, category_id):
    if request.method == 'POST':
        category = get_object_or_404(Category, pk=category_id)
        name = request.POST.get('name', '').strip()
        icon = request.POST.get('icon', '✨').strip()
        description = request.POST.get('description', '').strip()
        new_slug = request.POST.get('slug', '').strip()

        if not name:
            messages.error(request, 'Category name cannot be empty.')
            return redirect('categories')

        target_slug = slugify(new_slug) if new_slug else slugify(name)
        if not target_slug:
            target_slug = category.slug

        conflict = Category.objects.filter(~Q(pk=category.id), Q(name__iexact=name) | Q(slug=target_slug)).first()
        if conflict:
            messages.error(request, f'The category name or slug is already in use by "{conflict.name}".')
            return redirect('categories')

        old_slug = category.slug
        category.name = name
        category.icon = icon or '✨'
        category.description = description
        category.slug = target_slug
        category.save()

        if old_slug != target_slug:
            Product.objects.filter(category=old_slug).update(category=target_slug)

        messages.success(request, f'Category "{name}" ({category.icon}) was updated successfully!')
    return redirect('categories')


def delete_category(request, category_id):
    if request.method == 'POST':
        category = get_object_or_404(Category, pk=category_id)
        cat_name = category.name
        cat_slug = category.slug

        reassign_slug = request.POST.get('reassign_to', '').strip()
        affected_count = Product.objects.filter(category=cat_slug).count()

        with transaction.atomic():
            if affected_count > 0:
                if not reassign_slug or reassign_slug == cat_slug:
                    fallback_cat = Category.objects.exclude(pk=category.id).first()
                    reassign_slug = fallback_cat.slug if fallback_cat else 'uncategorized'
                Product.objects.filter(category=cat_slug).update(category=reassign_slug)

            category.delete()

        if affected_count > 0:
            messages.success(request, f'Category "{cat_name}" has been deleted. {affected_count} affected product(s) were reassigned to "{reassign_slug}".')
        else:
            messages.success(request, f'Category "{cat_name}" has been deleted successfully.')
    return redirect('categories')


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

    # 1. Validation Phase: Check if any item has 0 stock or requested quantity exceeds available stock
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

    # 2. Execution Phase: Save sales and deduct inventory inside atomic transaction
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
                product_name=product.name,
                product_barcode=product.barcode,
                variant_name=variant_name,
                quantity_sold=qty,
                unit_price=unit_price,
                total_amount=line_total,
            )
            if variant_obj:
                variant_obj.stock = max(0, variant_obj.stock - qty)
                variant_obj.save()
                product.quantity = sum(v.stock for v in product.variants.all())
                product.save()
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


def update_variant_stock(request, variant_id):
    if request.method == 'POST':
        variant_obj = get_object_or_404(ProductVariant, pk=variant_id)
        product = variant_obj.product
        old_total = product.total_stock
        change = request.POST.get('change')
        if change == 'inc':
            variant_obj.stock += 1
        elif change == 'dec' and variant_obj.stock > 0:
            variant_obj.stock -= 1
        variant_obj.save()
        product.quantity = sum(v.stock for v in product.variants.all())
        product.save()
        if change == 'inc':
            InventoryHistory.objects.create(
                product=product,
                action='RESTOCKED',
                barcode=product.barcode,
                product_name=product.name,
                category=product.category_display,
                variant_summary=variant_obj.name,
                quantity_added=1,
                previous_stock=old_total,
                new_stock=product.quantity,
                price=product.selling_price,
                notes=f'Quick +1 restock ({variant_obj.name})',
            )
    return redirect(request.META.get('HTTP_REFERER', 'inventory'))


def update_stock(request, pk):
    if request.method == 'POST':
        product = get_object_or_404(Product, pk=pk)
        old_total = product.total_stock
        change = request.POST.get('change')
        if change == 'inc':
            product.quantity += 1
        elif change == 'dec' and product.quantity > 0:
            product.quantity -= 1
        product.save()
        if change == 'inc':
            InventoryHistory.objects.create(
                product=product,
                action='RESTOCKED',
                barcode=product.barcode,
                product_name=product.name,
                category=product.category_display,
                variant_summary=product.variant or 'Standard',
                quantity_added=1,
                previous_stock=old_total,
                new_stock=product.quantity,
                price=product.selling_price,
                notes='Quick +1 restock',
            )
    return redirect('inventory')


@transaction.atomic
def delete_product(request, pk):
    if request.method == 'POST':
        try:
            product = get_object_or_404(Product, pk=pk)
            name = product.name
            # Log deleted product details before removing from inventory
            sales_agg = product.sales.aggregate(
                qty=Sum('quantity_sold'),
                rev=Sum('total_amount'),
            )
            DeletedProductLog.objects.create(
                barcode=product.barcode,
                name=product.name,
                category=product.category_display,
                price=product.selling_price,
                last_stock=product.total_stock,
                units_sold=sales_agg['qty'] or 0,
                total_sales=sales_agg['rev'] or Decimal('0.00'),
            )
            # Preserve historical sales records by snapshotting product details before deletion
            product.sales.update(product_name=product.name, product_barcode=product.barcode)
            product.variants.all().delete()
            product.delete()
            messages.success(request, f'Product "{name}" deleted successfully. Historical sales records were preserved.')
        except Exception as e:
            messages.error(request, f'Error deleting product: {str(e)}')
    return redirect('inventory')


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

    # Find columns flexibly
    col_master_code = next((c for c in df.columns if 'master' in c.lower() and 'code' in c.lower()), None)
    if not col_master_code:
        col_master_code = next((c for c in df.columns if any(k in c.lower() for k in ['barcode', 'code', 'sku'])), None)

    col_name = next((c for c in df.columns if c.lower() == 'name' or 'app name' in c.lower() or 'product' in c.lower()), None)
    col_stock = next((c for c in df.columns if c.lower() == 'total' or 'stock in hand' in c.lower() or 'stock' in c.lower() or 'qty' in c.lower()), None)
    col_cost = next((c for c in df.columns if 'cost' in c.lower() or 'price' in c.lower()), None)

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
                display_name = f"{parts[0].strip()} - {parts[1].strip()}"
                variant_name = parts[1].strip()
            else:
                display_name = raw_name
                variant_name = 'Standard'

            cat = detect_category(raw_name)

            existing_before = Product.objects.filter(barcode=raw_code).first()
            old_stock = existing_before.total_stock if existing_before else 0

            product, created = Product.objects.get_or_create(
                barcode=raw_code,
                defaults={
                    'name': display_name,
                    'category': cat,
                    'variant': variant_name,
                    'quantity': stock_val,
                    'price': price_val,
                }
            )

            if created:
                created_count += 1
            else:
                product.name = display_name
                product.category = cat
                product.variant = variant_name
                product.quantity = stock_val
                if price_val > 0 and product.price == 0:
                    product.price = price_val
                product.save()
                updated_count += 1

            var_obj, _ = ProductVariant.objects.get_or_create(
                product=product,
                name=variant_name,
                defaults={'stock': stock_val}
            )
            var_obj.stock = stock_val
            var_obj.save()

            if created:
                InventoryHistory.objects.create(
                    product=product,
                    action='IMPORTED',
                    barcode=product.barcode,
                    product_name=product.name,
                    category=product.category_display,
                    variant_summary=variant_name,
                    quantity_added=stock_val,
                    previous_stock=0,
                    new_stock=stock_val,
                    price=product.selling_price,
                    notes=f'Imported from {file.name}',
                )
            elif stock_val > old_stock:
                InventoryHistory.objects.create(
                    product=product,
                    action='IMPORTED',
                    barcode=product.barcode,
                    product_name=product.name,
                    category=product.category_display,
                    variant_summary=variant_name,
                    quantity_added=stock_val - old_stock,
                    previous_stock=old_stock,
                    new_stock=stock_val,
                    price=product.selling_price,
                    notes=f'Restocked via import ({file.name})',
                )

    messages.success(request, f'Successfully imported {created_count + updated_count} items ({created_count} added, {updated_count} updated). {skipped_count} skipped.')
    return redirect('inventory')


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


def barcode_lookup(request, barcode):
    code = barcode.strip()
    product = Product.objects.filter(barcode__iexact=code).first()
    if not product:
        product = Product.objects.filter(Q(barcode__icontains=code) | Q(name__icontains=code)).first()

    if product:
        variants = [{'id': v.id, 'name': v.name, 'stock': v.stock} for v in product.variants.all()]
        default_variant = product.variant or (variants[0]['name'] if variants else 'Standard')
        if variants:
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
    return JsonResponse({'found': False, 'error': f'Product with barcode / Master Code "{code}" not found.'})


def realtime_sales_api(request):
    total_sales_revenue = Sale.objects.aggregate(total=Sum('total_amount'))['total'] or Decimal('0.00')
    total_units_sold = Sale.objects.aggregate(total=Sum('quantity_sold'))['total'] or 0
    return JsonResponse({
        'total_sales_revenue': f"{total_sales_revenue:.2f}",
        'total_units_sold': total_units_sold,
    })


def _filter_inventory_history_qs(request):
    view_tab = request.GET.get('tab', 'products').strip().lower()
    if view_tab not in ('products', 'stock_in'):
        view_tab = 'products'
    search_query = request.GET.get('q', '').strip()
    category_filter = request.GET.get('category', 'all').strip().lower()
    action_filter = request.GET.get('action', 'ALL').strip().upper()
    if action_filter not in ('ALL', 'ADDED', 'RESTOCKED', 'IMPORTED'):
        action_filter = 'ALL'
    date_field = request.GET.get('date_field', 'created').strip().lower()
    if date_field not in ('updated', 'created', 'both'):
        date_field = 'created'
    date_mode = request.GET.get('date_mode', 'all').strip().lower()
    single_date = request.GET.get('single_date', '').strip()
    start_date_str = request.GET.get('start_date', '').strip()
    end_date_str = request.GET.get('end_date', '').strip()
    month_filter = request.GET.get('month_filter', '').strip()
    custom_days_str = request.GET.get('custom_days', '').strip()

    today = timezone.now().date()
    if date_mode not in ('all', 'day', 'range', 'month', 'custom_days'):
        date_mode = 'all'

    date_filter_label = 'All Dates'
    has_date_filter = False
    parsed_day = None
    parsed_start = None
    parsed_end = None
    parsed_month = None
    cutoff_date = None

    if date_mode == 'day' and single_date:
        try:
            parsed_day = datetime.strptime(single_date, '%Y-%m-%d').date()
            date_filter_label = parsed_day.strftime('%b %d, %Y')
            has_date_filter = True
        except ValueError:
            date_mode = 'all'
    elif date_mode == 'range' and (start_date_str or end_date_str):
        try:
            if start_date_str:
                parsed_start = datetime.strptime(start_date_str, '%Y-%m-%d').date()
            if end_date_str:
                parsed_end = datetime.strptime(end_date_str, '%Y-%m-%d').date()
        except ValueError:
            parsed_start = None
            parsed_end = None

        if parsed_start and parsed_end and parsed_start > parsed_end:
            parsed_start, parsed_end = parsed_end, parsed_start
            start_date_str = parsed_start.strftime('%Y-%m-%d')
            end_date_str = parsed_end.strftime('%Y-%m-%d')

        if parsed_start and parsed_end:
            date_filter_label = f"{parsed_start.strftime('%b %d')} – {parsed_end.strftime('%b %d, %Y')}"
            has_date_filter = True
        elif parsed_start:
            date_filter_label = f"From {parsed_start.strftime('%b %d, %Y')}"
            has_date_filter = True
        elif parsed_end:
            date_filter_label = f"Until {parsed_end.strftime('%b %d, %Y')}"
            has_date_filter = True
        else:
            date_mode = 'all'
    elif date_mode == 'month' and month_filter:
        try:
            parsed_month = datetime.strptime(month_filter, '%Y-%m')
            date_filter_label = parsed_month.strftime('%B %Y')
            has_date_filter = True
        except ValueError:
            date_mode = 'all'
    elif date_mode == 'custom_days' and custom_days_str:
        try:
            days_val = max(1, min(365, int(custom_days_str)))
            custom_days_str = str(days_val)
            cutoff_date = today - timezone.timedelta(days=days_val - 1)
            date_filter_label = 'Today' if days_val == 1 else f'Last {days_val} Days'
            has_date_filter = True
        except ValueError:
            date_mode = 'all'
    else:
        date_mode = 'all'

    if view_tab == 'stock_in':
        qs = InventoryHistory.objects.select_related('product').order_by('-created_at', '-id')
        if date_mode == 'day' and parsed_day:
            qs = qs.filter(created_at__date=parsed_day)
        elif date_mode == 'range':
            if parsed_start:
                qs = qs.filter(created_at__date__gte=parsed_start)
            if parsed_end:
                qs = qs.filter(created_at__date__lte=parsed_end)
        elif date_mode == 'month' and parsed_month:
            qs = qs.filter(created_at__year=parsed_month.year, created_at__month=parsed_month.month)
        elif date_mode == 'custom_days' and cutoff_date:
            qs = qs.filter(created_at__date__gte=cutoff_date)

        if action_filter != 'ALL':
            qs = qs.filter(action=action_filter)

        if search_query:
            qs = qs.filter(
                Q(product_name__icontains=search_query) |
                Q(barcode__icontains=search_query) |
                Q(category__icontains=search_query) |
                Q(variant_summary__icontains=search_query) |
                Q(notes__icontains=search_query)
            )
    else:
        order_field = '-created_at' if date_field == 'created' else '-updated_at'
        qs = Product.objects.prefetch_related('variants').order_by(order_field, '-id')

        def apply_date_q(lookup_kwargs_created, lookup_kwargs_updated):
            if date_field == 'created':
                return Q(**lookup_kwargs_created)
            elif date_field == 'updated':
                return Q(**lookup_kwargs_updated)
            return Q(**lookup_kwargs_created) | Q(**lookup_kwargs_updated)

        if date_mode == 'day' and parsed_day:
            qs = qs.filter(apply_date_q({'created_at__date': parsed_day}, {'updated_at__date': parsed_day}))
        elif date_mode == 'range':
            c_kw = {}
            u_kw = {}
            if parsed_start:
                c_kw['created_at__date__gte'] = parsed_start
                u_kw['updated_at__date__gte'] = parsed_start
            if parsed_end:
                c_kw['created_at__date__lte'] = parsed_end
                u_kw['updated_at__date__lte'] = parsed_end
            if c_kw or u_kw:
                qs = qs.filter(apply_date_q(c_kw, u_kw))
        elif date_mode == 'month' and parsed_month:
            qs = qs.filter(apply_date_q(
                {'created_at__year': parsed_month.year, 'created_at__month': parsed_month.month},
                {'updated_at__year': parsed_month.year, 'updated_at__month': parsed_month.month},
            ))
        elif date_mode == 'custom_days' and cutoff_date:
            qs = qs.filter(apply_date_q({'created_at__date__gte': cutoff_date}, {'updated_at__date__gte': cutoff_date}))

        if category_filter and category_filter != 'all':
            qs = qs.filter(category__iexact=category_filter)

        if search_query:
            qs = qs.filter(
                Q(name__icontains=search_query) |
                Q(barcode__icontains=search_query) |
                Q(category__icontains=search_query) |
                Q(variant__icontains=search_query) |
                Q(variants__name__icontains=search_query)
            ).distinct()

    return {
        'qs': qs,
        'view_tab': view_tab,
        'search_query': search_query,
        'category_filter': category_filter,
        'action_filter': action_filter,
        'date_field': date_field,
        'date_mode': date_mode,
        'single_date': single_date,
        'start_date': start_date_str,
        'end_date': end_date_str,
        'month_filter': month_filter,
        'custom_days': custom_days_str,
        'date_filter_label': date_filter_label,
        'has_date_filter': has_date_filter,
    }


def inventory_history_view(request):
    ctx = _filter_inventory_history_qs(request)
    qs = ctx['qs']
    view_tab = ctx['view_tab']
    date_field = ctx['date_field']

    page_number = request.GET.get('page', 1)
    per_page_param = request.GET.get('per_page', '15').strip()
    try:
        per_page = int(per_page_param)
        if per_page not in [10, 15, 25, 50]:
            per_page = 15
    except ValueError:
        per_page = 15

    # Precompute total units sold per product from Sale table
    sold_by_product = dict(
        Sale.objects.filter(product_id__isnull=False)
        .values('product_id')
        .annotate(sold_qty=Sum('quantity_sold'))
        .values_list('product_id', 'sold_qty')
    )

    if view_tab == 'stock_in':
        filtered_entries = list(qs)
        total_products_added = len(filtered_entries)
        total_stock_units = sum(max(0, e.quantity_added) for e in filtered_entries)
        total_sold_units = 0
        total_est_entered = total_stock_units
        total_stock_value = sum((e.added_value for e in filtered_entries), Decimal('0.00'))
        distinct_dates_count = len({e.created_at.date() for e in filtered_entries})

        all_dates_qs = InventoryHistory.objects.all()
        if ctx['action_filter'] != 'ALL':
            all_dates_qs = all_dates_qs.filter(action=ctx['action_filter'])
        if ctx['search_query']:
            all_dates_qs = all_dates_qs.filter(
                Q(product_name__icontains=ctx['search_query']) |
                Q(barcode__icontains=ctx['search_query']) |
                Q(category__icontains=ctx['search_query']) |
                Q(variant_summary__icontains=ctx['search_query']) |
                Q(notes__icontains=ctx['search_query'])
            )

        daily_groups = {}
        for entry in all_dates_qs:
            d = entry.created_at.date()
            if d not in daily_groups:
                daily_groups[d] = {
                    'date_iso': d.strftime('%Y-%m-%d'),
                    'date_label': d.strftime('%b %d, %Y'),
                    'products_count': 0,
                    'stock_sum': 0,
                }
            daily_groups[d]['products_count'] += 1
            daily_groups[d]['stock_sum'] += max(0, entry.quantity_added)
        daily_quick_summary = [daily_groups[d] for d in sorted(daily_groups.keys(), reverse=True)]

        paginator = Paginator(qs, per_page)
        page_obj = paginator.get_page(page_number)
    else:
        filtered_products = list(qs)
        total_products_added = len(filtered_products)
        total_stock_units = sum(p.total_stock for p in filtered_products)
        total_sold_units = sum(sold_by_product.get(p.id, 0) for p in filtered_products)
        total_est_entered = total_stock_units + total_sold_units
        total_stock_value = sum((p.selling_price * p.total_stock for p in filtered_products), Decimal('0.00'))

        if date_field == 'created':
            distinct_dates_count = len({p.created_at.date() for p in filtered_products})
        elif date_field == 'updated':
            distinct_dates_count = len({p.updated_at.date() for p in filtered_products})
        else:
            distinct_dates_count = len({p.created_at.date() for p in filtered_products} | {p.updated_at.date() for p in filtered_products})

        all_dates_qs = Product.objects.prefetch_related('variants').all()
        if ctx['category_filter'] and ctx['category_filter'] != 'all':
            all_dates_qs = all_dates_qs.filter(category__iexact=ctx['category_filter'])
        if ctx['search_query']:
            all_dates_qs = all_dates_qs.filter(
                Q(name__icontains=ctx['search_query']) |
                Q(barcode__icontains=ctx['search_query']) |
                Q(category__icontains=ctx['search_query']) |
                Q(variant__icontains=ctx['search_query']) |
                Q(variants__name__icontains=ctx['search_query'])
            ).distinct()

        daily_groups = {}
        for prod in all_dates_qs:
            if date_field == 'created':
                dates_for_prod = [prod.created_at.date()]
            elif date_field == 'updated':
                dates_for_prod = [prod.updated_at.date()]
            else:
                dates_for_prod = list({prod.created_at.date(), prod.updated_at.date()})

            for d in dates_for_prod:
                if d not in daily_groups:
                    daily_groups[d] = {
                        'date_iso': d.strftime('%Y-%m-%d'),
                        'date_label': d.strftime('%b %d, %Y'),
                        'products_count': 0,
                        'stock_sum': 0,
                    }
                daily_groups[d]['products_count'] += 1
                daily_groups[d]['stock_sum'] += prod.total_stock
        daily_quick_summary = [daily_groups[d] for d in sorted(daily_groups.keys(), reverse=True)]

        paginator = Paginator(qs, per_page)
        page_obj = paginator.get_page(page_number)
        for p in page_obj:
            p.units_sold_total = sold_by_product.get(p.id, 0)
            p.est_total_entered = p.total_stock + p.units_sold_total

    return render(request, 'Pages/InventoryHistory.html', {
        'page_title': 'Inventory History',
        'current_page': 'inventory_history',
        'products_history': page_obj,
        'page_obj': page_obj,
        'per_page': per_page,
        'total_products_added': total_products_added,
        'total_stock_units': total_stock_units,
        'total_sold_units': total_sold_units,
        'total_est_entered': total_est_entered,
        'total_stock_value': total_stock_value,
        'distinct_dates_count': distinct_dates_count,
        'daily_quick_summary': daily_quick_summary[:10],
        **ctx,
    })


def export_inventory_history_csv(request):
    ctx = _filter_inventory_history_qs(request)
    view_tab = ctx['view_tab']
    qs = ctx['qs'].order_by('created_at', 'id')

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    prefix = 'inventory_stock_in_log' if view_tab == 'stock_in' else 'inventory_history_products'
    filename = f"{prefix}_{timezone.now().strftime('%Y%m%d_%H%M%S')}.csv"
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response.write('\ufeff')

    writer = csv.writer(response)
    if view_tab == 'stock_in':
        writer.writerow([
            'Date & Time', 'Action', 'Master Code', 'Product Name', 'Category',
            'Variant(s)', 'Qty Added', 'Previous Stock', 'New Stock',
            'Unit Price (PHP)', 'Added Value (PHP)', 'Notes'
        ])
        for entry in qs:
            writer.writerow([
                entry.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                entry.get_action_display(),
                entry.barcode,
                entry.product_name,
                entry.category,
                entry.variant_summary,
                entry.quantity_added,
                entry.previous_stock,
                entry.new_stock,
                f"{entry.price:.2f}",
                f"{entry.added_value:.2f}",
                entry.notes,
            ])
    else:
        sold_by_product = dict(
            Sale.objects.filter(product_id__isnull=False)
            .values('product_id')
            .annotate(sold_qty=Sum('quantity_sold'))
            .values_list('product_id', 'sold_qty')
        )
        writer.writerow([
            'Date Added', 'Last Updated', 'Master Code', 'Product Name', 'Category',
            'Variant(s)', 'Current Stock', 'Total Sold', 'Est. Total Entered (Stock + Sold)',
            'Unit Price (PHP)', 'Current Stock Value (PHP)'
        ])
        for p in qs:
            variants_list = [f"{v.name}: {v.stock} pcs" for v in p.variants.all()]
            variants_str = ", ".join(variants_list) if variants_list else (p.variant or 'Standard')
            sold_qty = sold_by_product.get(p.id, 0)
            est_entered = p.total_stock + sold_qty
            stock_val = p.selling_price * p.total_stock
            writer.writerow([
                p.created_at.strftime('%Y-%m-%d %H:%M:%S'),
                p.updated_at.strftime('%Y-%m-%d %H:%M:%S'),
                p.barcode,
                p.name,
                p.category_display,
                variants_str,
                p.total_stock,
                sold_qty,
                est_entered,
                f"{p.selling_price:.2f}",
                f"{stock_val:.2f}",
            ])
    return response
