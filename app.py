from flask import Flask, request, jsonify, render_template, send_file
from datetime import datetime
import io
from database import get_db, init_db, get_settings, save_settings

app = Flask(__name__)


def parse_dt(s):
    s = s.strip().replace('T', ' ')
    for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M']:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"Ungültiges Datum: {s}")


def calc_entry(entry):
    e = dict(entry)
    try:
        start = parse_dt(e['start_time'])
        end = parse_dt(e['end_time'])
        hours = (end - start).total_seconds() / 3600
        e['hours'] = round(hours, 2)
        e['amount'] = round(hours * e['hourly_rate'], 2)
    except Exception:
        e['hours'] = 0
        e['amount'] = 0
    return e


def de_money(n):
    s = f'{n:,.2f}'
    return s.replace(',', 'X').replace('.', ',').replace('X', '.') + ' €'


def de_num(n, dec=2):
    s = f'{n:,.{dec}f}'
    return s.replace(',', 'X').replace('.', ',').replace('X', '.')


@app.route('/')
def index():
    return render_template('index.html')


# --- Kunden ---

@app.route('/api/customers', methods=['GET', 'POST'])
def customers():
    conn = get_db()
    if request.method == 'GET':
        rows = conn.execute('SELECT * FROM customers ORDER BY name').fetchall()
        conn.close()
        return jsonify([dict(r) for r in rows])
    data = request.json
    conn.execute(
        'INSERT INTO customers (name, company, address, email, phone) VALUES (?, ?, ?, ?, ?)',
        (data['name'], data.get('company', ''), data.get('address', ''),
         data.get('email', ''), data.get('phone', ''))
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/customers/<int:cid>', methods=['GET', 'PUT', 'DELETE'])
def customer_detail(cid):
    conn = get_db()
    if request.method == 'GET':
        row = conn.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone()
        conn.close()
        return jsonify(dict(row)) if row else ('Nicht gefunden', 404)
    if request.method == 'PUT':
        data = request.json
        conn.execute(
            'UPDATE customers SET name=?, company=?, address=?, email=?, phone=? WHERE id=?',
            (data['name'], data.get('company', ''), data.get('address', ''),
             data.get('email', ''), data.get('phone', ''), cid)
        )
        conn.commit()
        conn.close()
        return jsonify({'success': True})
    conn.execute('DELETE FROM customers WHERE id=?', (cid,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


# --- Zeiteinträge ---

@app.route('/api/entries', methods=['GET', 'POST'])
def entries():
    conn = get_db()
    if request.method == 'GET':
        customer_id = request.args.get('customer_id')
        date_from = request.args.get('from')
        date_to = request.args.get('to')
        query = (
            'SELECT e.*, c.name as customer_name '
            'FROM time_entries e '
            'JOIN customers c ON e.customer_id = c.id '
            'WHERE 1=1'
        )
        params = []
        if customer_id:
            query += ' AND e.customer_id = ?'
            params.append(customer_id)
        if date_from:
            query += ' AND e.start_time >= ?'
            params.append(date_from)
        if date_to:
            query += ' AND e.start_time <= ?'
            params.append(date_to + 'T23:59:59')
        query += ' ORDER BY e.start_time DESC'
        rows = conn.execute(query, params).fetchall()
        conn.close()
        return jsonify([calc_entry(r) for r in rows])
    data = request.json
    conn.execute(
        'INSERT INTO time_entries (customer_id, start_time, end_time, hourly_rate, description) '
        'VALUES (?, ?, ?, ?, ?)',
        (data['customer_id'], data['start_time'], data['end_time'],
         float(data['hourly_rate']), data.get('description', ''))
    )
    conn.commit()
    conn.close()
    return jsonify({'success': True})


@app.route('/api/entries/<int:eid>', methods=['PUT', 'DELETE'])
def entry_detail(eid):
    conn = get_db()
    if request.method == 'PUT':
        data = request.json
        conn.execute(
            'UPDATE time_entries SET customer_id=?, start_time=?, end_time=?, '
            'hourly_rate=?, description=? WHERE id=?',
            (data['customer_id'], data['start_time'], data['end_time'],
             float(data['hourly_rate']), data.get('description', ''), eid)
        )
        conn.commit()
        conn.close()
        return jsonify({'success': True})
    conn.execute('DELETE FROM time_entries WHERE id=?', (eid,))
    conn.commit()
    conn.close()
    return jsonify({'success': True})


# --- Einstellungen ---

@app.route('/api/settings', methods=['GET', 'POST'])
def settings_route():
    if request.method == 'GET':
        return jsonify(get_settings())
    save_settings(request.json)
    return jsonify({'success': True})


# --- Rechnung PDF ---

@app.route('/api/invoice/<int:cid>/pdf')
def invoice_pdf(cid):
    date_from = request.args.get('from', '')
    date_to = request.args.get('to', '')
    conn = get_db()
    customer = conn.execute('SELECT * FROM customers WHERE id=?', (cid,)).fetchone()
    if not customer:
        conn.close()
        return 'Kunde nicht gefunden', 404
    query = 'SELECT * FROM time_entries WHERE customer_id=?'
    params = [cid]
    if date_from:
        query += ' AND start_time >= ?'
        params.append(date_from)
    if date_to:
        query += ' AND start_time <= ?'
        params.append(date_to + 'T23:59:59')
    query += ' ORDER BY start_time'
    raw_entries = conn.execute(query, params).fetchall()
    if not raw_entries:
        conn.close()
        return 'Keine Einträge für diesen Zeitraum gefunden', 404
    s = get_settings()
    counter = int(s.get('invoice_counter', 1))
    save_settings({'invoice_counter': str(counter + 1)})
    conn.close()
    entry_list = [calc_entry(e) for e in raw_entries]
    pdf_buf = make_invoice_pdf(dict(customer), entry_list, s, counter, date_from, date_to)
    safe_name = dict(customer)['name'].replace(' ', '_').replace('/', '-')
    filename = f'Rechnung_{counter:04d}_{safe_name}.pdf'
    return send_file(pdf_buf, mimetype='application/pdf',
                     as_attachment=False, download_name=filename)


def make_invoice_pdf(customer, entries, s, counter, date_from, date_to):
    from fpdf import FPDF

    def m(n):
        val = f'{n:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
        return f'{val} EUR'

    tax_rate = float(s.get('tax_rate', 19))
    payment_days = s.get('payment_days', '14')
    iban = s.get('company_iban', '') or ''

    now = datetime.now()
    inv_no = f'{counter:04d}'
    inv_date = now.strftime('%d.%m.%Y')

    period_str = ''
    if date_from and date_to:
        try:
            df = datetime.fromisoformat(date_from).strftime('%d.%m.%Y')
            dt = datetime.fromisoformat(date_to).strftime('%d.%m.%Y')
            period_str = f'{df} - {dt}'
        except Exception:
            period_str = f'{date_from} - {date_to}'
    elif date_from:
        try:
            period_str = f'ab {datetime.fromisoformat(date_from).strftime("%d.%m.%Y")}'
        except Exception:
            period_str = date_from

    pdf = FPDF(format='A4')
    pdf.add_page()
    pdf.set_margins(20, 20, 20)
    pdf.set_auto_page_break(auto=True, margin=20)

    # Kopfzeile: Firma links, RECHNUNG rechts
    pdf.set_font('Helvetica', 'B', 14)
    pdf.set_text_color(26, 58, 107)
    pdf.cell(0, 8, s.get('company_name', ''), ln=True)
    pdf.set_font('Helvetica', '', 9)
    pdf.set_text_color(80, 80, 80)
    for line in (s.get('company_address', '') or '').split('\n'):
        if line.strip():
            pdf.cell(0, 5, line.strip(), ln=True)
    if s.get('company_email'):
        pdf.cell(0, 5, s.get('company_email', ''), ln=True)
    if s.get('company_phone'):
        pdf.cell(0, 5, s.get('company_phone', ''), ln=True)

    # RECHNUNG rechts oben
    pdf.set_xy(110, 20)
    pdf.set_font('Helvetica', 'B', 28)
    pdf.set_text_color(26, 58, 107)
    pdf.cell(80, 12, 'RECHNUNG', align='R', ln=True)

    pdf.set_font('Helvetica', '', 9)
    pdf.set_text_color(60, 60, 60)
    pdf.set_xy(110, pdf.get_y())
    pdf.cell(80, 6, f'Rechnungsnummer: {inv_no}', align='R', ln=True)
    pdf.set_xy(110, pdf.get_y())
    pdf.cell(80, 6, f'Datum: {inv_date}', align='R', ln=True)
    if period_str:
        pdf.set_xy(110, pdf.get_y())
        pdf.cell(80, 6, f'Zeitraum: {period_str}', align='R', ln=True)

    # Trennlinie
    y = max(pdf.get_y() + 4, 52)
    pdf.set_draw_color(26, 58, 107)
    pdf.set_line_width(0.6)
    pdf.line(20, y, 190, y)
    pdf.ln(6)

    # Kundenadresse
    pdf.set_font('Helvetica', '', 10)
    pdf.set_text_color(30, 30, 30)
    if customer.get('company'):
        pdf.cell(0, 6, customer['company'], ln=True)
    pdf.cell(0, 6, customer.get('name', ''), ln=True)
    for line in (customer.get('address') or '').split('\n'):
        if line.strip():
            pdf.cell(0, 6, line.strip(), ln=True)
    pdf.ln(8)

    # Tabellen-Header
    col_pos = [20, 28, 60, 120, 148, 170]  # x-Positionen
    col_w   = [8,  32, 60,  28,  22,  20]  # Breiten
    headers = ['Pos', 'Datum', 'Beschreibung', 'Zeit', 'Satz', 'Betrag']
    aligns  = ['C',   'L',    'L',             'L',    'R',    'R']

    pdf.set_fill_color(26, 58, 107)
    pdf.set_text_color(255, 255, 255)
    pdf.set_font('Helvetica', 'B', 8)
    row_h = 7
    for i, (h, w, a) in enumerate(zip(headers, col_w, aligns)):
        pdf.set_xy(col_pos[i], pdf.get_y())
        pdf.cell(w, row_h, h, fill=True, align=a)
    pdf.ln(row_h)

    # Einträge
    total_net = 0.0
    fill = False
    for idx, e in enumerate(entries, 1):
        try:
            dt_s = parse_dt(e['start_time'])
            dt_e = parse_dt(e['end_time'])
            date_str = dt_s.strftime('%d.%m.%Y')
            time_str = f"{dt_s.strftime('%H:%M')}-{dt_e.strftime('%H:%M')}"
        except Exception:
            date_str = e['start_time'][:10]
            time_str = ''

        desc = (e.get('description') or '').strip() or '-'
        hours = e.get('hours', 0)
        rate = e.get('hourly_rate', 0)
        amount = e.get('amount', 0)
        total_net += amount

        if fill:
            pdf.set_fill_color(245, 247, 250)
        else:
            pdf.set_fill_color(255, 255, 255)
        pdf.set_text_color(30, 30, 30)
        pdf.set_font('Helvetica', '', 8)

        row_y = pdf.get_y()
        pdf.set_xy(col_pos[0], row_y); pdf.cell(col_w[0], row_h, str(idx), fill=True, align='C')
        pdf.set_xy(col_pos[1], row_y); pdf.cell(col_w[1], row_h, date_str, fill=True)
        pdf.set_xy(col_pos[2], row_y); pdf.cell(col_w[2], row_h, desc[:38], fill=True)
        pdf.set_xy(col_pos[3], row_y); pdf.cell(col_w[3], row_h, time_str, fill=True)
        pdf.set_xy(col_pos[4], row_y); pdf.cell(col_w[4], row_h, m(rate), fill=True, align='R')
        pdf.set_xy(col_pos[5], row_y); pdf.cell(col_w[5], row_h, m(amount), fill=True, align='R')
        pdf.ln(row_h)
        fill = not fill

    pdf.ln(4)

    # Summen
    tax_amount = total_net * tax_rate / 100
    total_gross = total_net + tax_amount

    sum_x = 130
    sum_w1 = 38
    sum_w2 = 22

    pdf.set_font('Helvetica', '', 9)
    pdf.set_text_color(60, 60, 60)
    pdf.set_xy(sum_x, pdf.get_y())
    pdf.cell(sum_w1, 6, 'Nettobetrag:', align='R')
    pdf.cell(sum_w2, 6, m(total_net), align='R', ln=True)

    pdf.set_xy(sum_x, pdf.get_y())
    pdf.cell(sum_w1, 6, f'MwSt. ({de_num(tax_rate, 0)} %):', align='R')
    pdf.cell(sum_w2, 6, m(tax_amount), align='R', ln=True)

    pdf.set_draw_color(26, 58, 107)
    pdf.set_line_width(0.4)
    line_y = pdf.get_y()
    pdf.line(sum_x, line_y, 190, line_y)
    pdf.ln(1)

    pdf.set_font('Helvetica', 'B', 10)
    pdf.set_text_color(26, 58, 107)
    pdf.set_xy(sum_x, pdf.get_y())
    pdf.cell(sum_w1, 7, 'Gesamtbetrag:', align='R')
    pdf.cell(sum_w2, 7, m(total_gross), align='R', ln=True)

    pdf.ln(10)
    pdf.set_draw_color(150, 150, 150)
    pdf.set_line_width(0.3)
    pdf.line(20, pdf.get_y(), 190, pdf.get_y())
    pdf.ln(4)

    pdf.set_font('Helvetica', '', 8)
    pdf.set_text_color(100, 100, 100)
    pdf.cell(0, 5,
             f'Bitte ueberweisen Sie den Gesamtbetrag von {m(total_gross)} '
             f'innerhalb von {payment_days} Tagen.', ln=True)
    if iban:
        pdf.cell(0, 5, f'IBAN: {iban}', ln=True)

    buf = io.BytesIO(pdf.output())
    return buf


if __name__ == '__main__':
    import threading
    import time as _time

    init_db()

    def open_browser():
        import socket, os
        for _ in range(40):
            try:
                with socket.create_connection(('127.0.0.1', 5000), timeout=0.5):
                    break
            except OSError:
                _time.sleep(0.3)
        _time.sleep(0.2)
        try:
            os.startfile('http://localhost:5000')
        except Exception:
            pass

    threading.Thread(target=open_browser, daemon=True).start()
    print('\n=== Zeiterfassung & Abrechnung ===')
    print('Browser: http://localhost:5000')
    print('Beenden: Ctrl+C\n')
    app.run(debug=False, port=5000)
