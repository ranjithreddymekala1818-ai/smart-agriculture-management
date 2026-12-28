
from pathlib import Path
import os
import csv
import io
from contextlib import contextmanager
from functools import wraps
from datetime import date

import psycopg
from psycopg.rows import dict_row

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, session, Response, abort, send_file
)

from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename


BASE_DIR = Path(__file__).resolve().parent
DATABASE_URL = os.environ.get('DATABASE_URL')

app = Flask(__name__)

app.config.update(
    SECRET_KEY=os.environ.get(
        'SECRET_KEY',
        'change-this-secret-key-before-deployment'
    ),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Lax',
    MAX_CONTENT_LENGTH=6 * 1024 * 1024
)


@app.context_processor
def inject_globals():
    return {'now_date': date.today().strftime('%d %b %Y')}


@contextmanager
def get_db():
    if not DATABASE_URL:
        raise RuntimeError(
            'DATABASE_URL is not configured. Add the Render PostgreSQL URL.'
        )

    conn = psycopg.connect(DATABASE_URL, row_factory=dict_row)

    try:
        with conn:
            yield conn
    finally:
        conn.close()


def columns(db, table):
    rows = db.execute(
        'SELECT column_name FROM information_schema.columns '
        'WHERE table_schema = current_schema() AND table_name = %s',
        (table,)
    ).fetchall()

    return {r['column_name'] for r in rows}


def init_db():
    with get_db() as db:

        db.execute('''CREATE TABLE IF NOT EXISTS users (
            id BIGSERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password TEXT NOT NULL,
            phone TEXT DEFAULT '',
            village TEXT DEFAULT '',
            farm_size TEXT DEFAULT ''
        )''')

        db.execute('''CREATE TABLE IF NOT EXISTS farm_records (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL,
            farm_name TEXT NOT NULL,
            location TEXT NOT NULL,
            crop TEXT NOT NULL,
            area REAL NOT NULL,
            moisture REAL,
            temperature REAL,
            ph REAL,
            rainfall REAL,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )''')

        db.execute('''CREATE TABLE IF NOT EXISTS observations (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL,
            farm_name TEXT NOT NULL,
            crop TEXT NOT NULL,
            observed_on TEXT NOT NULL,
            soil_ph REAL,
            nitrogen REAL,
            phosphorus REAL,
            potassium REAL,
            moisture REAL,
            soil_temp REAL,
            air_temp REAL,
            humidity REAL,
            rainfall REAL,
            wind_speed REAL,
            weather TEXT DEFAULT '',
            plant_stage TEXT DEFAULT '',
            plant_health TEXT DEFAULT '',
            leaf_condition TEXT DEFAULT '',
            pest_status TEXT DEFAULT '',
            disease_symptoms TEXT DEFAULT '',
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )''')

        db.execute('''CREATE TABLE IF NOT EXISTS activities (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL,
            farm_name TEXT NOT NULL,
            crop TEXT DEFAULT '',
            title TEXT NOT NULL,
            category TEXT NOT NULL,
            due_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'Pending',
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )''')

        # Plant photo storage
        db.execute('''CREATE TABLE IF NOT EXISTS plant_photos (
            id BIGSERIAL PRIMARY KEY,
            user_id BIGINT NOT NULL,
            crop TEXT NOT NULL,
            filename TEXT NOT NULL,
            mime_type TEXT NOT NULL,
            image_data BYTEA NOT NULL,
            notes TEXT DEFAULT '',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
        )''')

        # Safe additive migration
        for name, typ in [
            ('phone', "TEXT DEFAULT ''"),
            ('village', "TEXT DEFAULT ''"),
            ('farm_size', "TEXT DEFAULT ''")
        ]:
            if name not in columns(db, 'users'):
                db.execute(
                    f'ALTER TABLE users ADD COLUMN {name} {typ}'
                )

        db.execute(
            'CREATE INDEX IF NOT EXISTS idx_records_user '
            'ON farm_records(user_id)'
        )

        db.execute(
            'CREATE INDEX IF NOT EXISTS idx_observations_user_date '
            'ON observations(user_id, observed_on)'
        )

        db.execute(
            'CREATE INDEX IF NOT EXISTS idx_activities_user_date '
            'ON activities(user_id, due_date)'
        )

        db.execute(
            'CREATE INDEX IF NOT EXISTS idx_plant_photos_user '
            'ON plant_photos(user_id)'
        )


def login_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to continue.', 'warning')
            return redirect(url_for('login'))

        return fn(*args, **kwargs)

    return wrapper


def current_user():
    if 'user_id' not in session:
        return None

    with get_db() as db:
        return db.execute(
            'SELECT * FROM users WHERE id=%s',
            (session['user_id'],)
        ).fetchone()


def owned(table, item_id):
    allowed_tables = {
        'farm_records',
        'observations',
        'activities'
    }

    if table not in allowed_tables:
        abort(400)

    with get_db() as db:
        row = db.execute(
            f'SELECT * FROM {table} WHERE id=%s AND user_id=%s',
            (item_id, session['user_id'])
        ).fetchone()

    if not row:
        abort(404)

    return row


def number(name, low=None, high=None, required=False):
    raw = request.form.get(name, '').strip()

    if not raw:
        if required:
            raise ValueError(name)
        return None

    value = float(raw)

    if low is not None and value < low:
        raise ValueError(name)

    if high is not None and value > high:
        raise ValueError(name)

    return value


# HOME

@app.route('/')
def home():
    return redirect(
        url_for('dashboard' if 'user_id' in session else 'login')
    )


# REGISTRATION

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':

        name = request.form.get('name', '').strip()
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        if not name or '@' not in email or len(password) < 8:
            flash(
                'Enter a valid name and email. Password must contain '
                'at least 8 characters.',
                'danger'
            )
        else:
            try:
                with get_db() as db:
                    db.execute(
                        'INSERT INTO users(name,email,password) '
                        'VALUES(%s,%s,%s)',
                        (
                            name,
                            email,
                            generate_password_hash(password)
                        )
                    )

                flash('Account created. Please log in.', 'success')
                return redirect(url_for('login'))

            except psycopg.IntegrityError:
                flash('That email is already registered.', 'danger')

    return render_template('register.html')


# LOGIN

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':

        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')

        with get_db() as db:
            user = db.execute(
                'SELECT * FROM users WHERE email=%s',
                (email,)
            ).fetchone()

        if user and check_password_hash(user['password'], password):
            session.clear()
            session['user_id'] = user['id']
            session['user_name'] = user['name']

            return redirect(url_for('dashboard'))

        flash('Incorrect email or password.', 'danger')

    return render_template('login.html')


# LOGOUT

@app.route('/logout', methods=['POST'])
def logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('login'))


# DASHBOARD

@app.route('/dashboard')
@login_required
def dashboard():

    uid = session['user_id']
    today = date.today().isoformat()

    with get_db() as db:

        user = db.execute(
            'SELECT * FROM users WHERE id=%s',
            (uid,)
        ).fetchone()

        stats = db.execute(
            'SELECT COUNT(*) total, COUNT(DISTINCT crop) crops, '
            'AVG(moisture) moisture FROM farm_records WHERE user_id=%s',
            (uid,)
        ).fetchone()

        obs = db.execute(
            'SELECT * FROM observations WHERE user_id=%s '
            'ORDER BY observed_on DESC,id DESC LIMIT 1',
            (uid,)
        ).fetchone()

        tasks = db.execute(
            "SELECT * FROM activities WHERE user_id=%s "
            "AND status!='Completed' ORDER BY due_date LIMIT 5",
            (uid,)
        ).fetchall()

        recent = db.execute(
            'SELECT * FROM farm_records WHERE user_id=%s '
            'ORDER BY id DESC LIMIT 5',
            (uid,)
        ).fetchall()

        obs_count = db.execute(
            'SELECT COUNT(*) n FROM observations WHERE user_id=%s',
            (uid,)
        ).fetchone()['n']

        pending = db.execute(
            "SELECT COUNT(*) n FROM activities "
            "WHERE user_id=%s AND status!='Completed'",
            (uid,)
        ).fetchone()['n']

    return render_template(
        'dashboard.html',
        user=user,
        stats=stats,
        obs=obs,
        tasks=tasks,
        recent=recent,
        obs_count=obs_count,
        pending=pending,
        today=today
    )


# PROFILE

@app.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():

    user = current_user()

    if request.method == 'POST':

        name = request.form.get('name', '').strip()

        if not name:
            flash('Name cannot be empty.', 'danger')
        else:
            with get_db() as db:
                db.execute(
                    'UPDATE users SET name=%s,phone=%s,village=%s,'
                    'farm_size=%s WHERE id=%s',
                    (
                        name,
                        request.form.get('phone', '').strip(),
                        request.form.get('village', '').strip(),
                        request.form.get('farm_size', '').strip(),
                        user['id']
                    )
                )

            session['user_name'] = name
            flash('Profile updated.', 'success')
            return redirect(url_for('profile'))

    return render_template('profile.html', user=user)


# FARM RECORDS

@app.route('/records')
@login_required
def records():

    with get_db() as db:
        rows = db.execute(
            'SELECT * FROM farm_records WHERE user_id=%s ORDER BY id DESC',
            (session['user_id'],)
        ).fetchall()

    return render_template('records.html', records=rows)


@app.route('/add-record', methods=['GET', 'POST'])
@login_required
def add_record():

    if request.method == 'POST':
        try:
            farm = request.form.get('farm_name', '').strip()
            loc = request.form.get('location', '').strip()
            crop = request.form.get('crop', '').strip()
            area = number('area', 0.01, required=True)

            if not all([farm, loc, crop]):
                raise ValueError('required')

            moisture = number('moisture', 0, 100)
            temp = number('temperature', -20, 65)
            ph = number('ph', 0, 14)
            rain = number('rainfall', 0, 10000)

            with get_db() as db:
                db.execute(
                    'INSERT INTO farm_records(user_id,farm_name,location,'
                    'crop,area,moisture,temperature,ph,rainfall,notes) '
                    'VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                    (
                        session['user_id'],
                        farm,
                        loc,
                        crop,
                        area,
                        moisture,
                        temp,
                        ph,
                        rain,
                        request.form.get('notes', '').strip()
                    )
                )

            flash('Farm record saved successfully.', 'success')
            return redirect(url_for('records'))

        except (ValueError, TypeError):
            flash(
                'Check required fields and numeric ranges. '
                'Soil pH: 0–14; moisture: 0–100%.',
                'danger'
            )

    return render_template('add_record.html')


@app.route('/records/<int:item_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_record(item_id):

    record = owned('farm_records', item_id)

    if request.method == 'POST':
        try:
            farm = request.form.get('farm_name', '').strip()
            loc = request.form.get('location', '').strip()
            crop = request.form.get('crop', '').strip()
            area = number('area', 0.01, required=True)

            if not all([farm, loc, crop]):
                raise ValueError('required')

            values = (
                farm,
                loc,
                crop,
                area,
                number('moisture', 0, 100),
                number('temperature', -20, 65),
                number('ph', 0, 14),
                number('rainfall', 0, 10000),
                request.form.get('notes', '').strip(),
                item_id,
                session['user_id']
            )

            with get_db() as db:
                db.execute(
                    'UPDATE farm_records SET farm_name=%s,location=%s,'
                    'crop=%s,area=%s,moisture=%s,temperature=%s,ph=%s,'
                    'rainfall=%s,notes=%s WHERE id=%s AND user_id=%s',
                    values
                )

            flash('Farm record updated successfully.', 'success')
            return redirect(url_for('records'))

        except (ValueError, TypeError):
            flash('Check required fields and numeric ranges.', 'danger')

    return render_template('edit_record.html', record=record)


@app.route('/delete-record/<int:item_id>', methods=['POST'])
@login_required
def delete_record(item_id):

    with get_db() as db:
        db.execute(
            'DELETE FROM farm_records WHERE id=%s AND user_id=%s',
            (item_id, session['user_id'])
        )

    flash('Farm record deleted.', 'success')
    return redirect(url_for('records'))


# PLANT GROWTH STAGES

STAGES = [
    'Seed preparation',
    'Sowing',
    'Germination',
    'Seedling',
    'Vegetative growth',
    'Flowering',
    'Fruiting',
    'Maturity',
    'Harvesting',
    'Post-harvest'
]


# SOIL AND PLANT MONITORING

@app.route('/monitoring')
@login_required
def monitoring():

    with get_db() as db:
        rows = db.execute(
            'SELECT * FROM observations WHERE user_id=%s '
            'ORDER BY observed_on DESC,id DESC',
            (session['user_id'],)
        ).fetchall()

    return render_template(
        'monitoring.html',
        observations=rows,
        stages=STAGES
    )


@app.route('/monitoring/add', methods=['GET', 'POST'])
@login_required
def add_observation():

    if request.method == 'POST':
        try:
            farm = request.form.get('farm_name', '').strip()
            crop = request.form.get('crop', '').strip()
            day = request.form.get('observed_on') or date.today().isoformat()

            if not farm or not crop:
                raise ValueError('farm/crop')

            vals = [
                number('soil_ph', 0, 14),
                number('nitrogen', 0, 10000),
                number('phosphorus', 0, 10000),
                number('potassium', 0, 10000),
                number('moisture', 0, 100),
                number('soil_temp', -20, 80),
                number('air_temp', -20, 65),
                number('humidity', 0, 100),
                number('rainfall', 0, 10000),
                number('wind_speed', 0, 300)
            ]

            if request.form.get('plant_stage') not in STAGES:
                raise ValueError('stage')

            data = (
                session['user_id'],
                farm,
                crop,
                day,
                *vals,
                request.form.get('weather', '').strip(),
                request.form.get('plant_stage'),
                request.form.get('plant_health', 'Not assessed'),
                request.form.get('leaf_condition', '').strip(),
                request.form.get('pest_status', 'Not observed'),
                request.form.get('disease_symptoms', '').strip(),
                request.form.get('notes', '').strip()
            )

            with get_db() as db:
                db.execute(
                    '''INSERT INTO observations(
                        user_id,farm_name,crop,observed_on,soil_ph,
                        nitrogen,phosphorus,potassium,moisture,
                        soil_temp,air_temp,humidity,rainfall,wind_speed,
                        weather,plant_stage,plant_health,leaf_condition,
                        pest_status,disease_symptoms,notes
                    )
                    VALUES(
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,
                        %s,%s,%s,%s,%s,%s,%s,%s,%s,%s
                    )''',
                    data
                )

            flash(
                'Soil, climate and plant observation saved.',
                'success'
            )
            return redirect(url_for('monitoring'))

        except (ValueError, TypeError):
            flash(
                'Please check the date, growth stage and numeric ranges.',
                'danger'
            )

    return render_template(
        'observation_form.html',
        stages=STAGES,
        today=date.today().isoformat()
    )


@app.route('/monitoring/<int:item_id>/delete', methods=['POST'])
@login_required
def delete_observation(item_id):

    owned('observations', item_id)

    with get_db() as db:
        db.execute(
            'DELETE FROM observations WHERE id=%s AND user_id=%s',
            (item_id, session['user_id'])
        )

    flash('Observation deleted.', 'success')
    return redirect(url_for('monitoring'))


# FARM ACTIVITIES

@app.route('/activities')
@login_required
def activities():

    with get_db() as db:
        rows = db.execute(
            "SELECT * FROM activities WHERE user_id=%s "
            "ORDER BY CASE status WHEN 'Pending' THEN 0 "
            "WHEN 'In progress' THEN 1 ELSE 2 END,due_date",
            (session['user_id'],)
        ).fetchall()

    return render_template(
        'activities.html',
        activities=rows,
        today=date.today().isoformat()
    )


@app.route('/activities/add', methods=['GET', 'POST'])
@login_required
def add_activity():

    if request.method == 'POST':

        farm = request.form.get('farm_name', '').strip()
        title = request.form.get('title', '').strip()
        due = request.form.get('due_date', '')
        category = request.form.get('category', 'Other')

        if not farm or not title or not due:
            flash('Farm, activity and due date are required.', 'danger')
        else:
            with get_db() as db:
                db.execute(
                    'INSERT INTO activities(user_id,farm_name,crop,title,'
                    'category,due_date,notes) VALUES(%s,%s,%s,%s,%s,%s,%s)',
                    (
                        session['user_id'],
                        farm,
                        request.form.get('crop', '').strip(),
                        title,
                        category,
                        due,
                        request.form.get('notes', '').strip()
                    )
                )

            flash('Farm activity added to your planner.', 'success')
            return redirect(url_for('activities'))

    return render_template(
        'activity_form.html',
        today=date.today().isoformat()
    )


@app.route('/activities/<int:item_id>/status', methods=['POST'])
@login_required
def activity_status(item_id):

    owned('activities', item_id)
    status = request.form.get('status')

    if status not in ['Pending', 'In progress', 'Completed']:
        abort(400)

    with get_db() as db:
        db.execute(
            'UPDATE activities SET status=%s WHERE id=%s AND user_id=%s',
            (status, item_id, session['user_id'])
        )

    flash('Activity status updated.', 'success')
    return redirect(url_for('activities'))


@app.route('/activities/<int:item_id>/delete', methods=['POST'])
@login_required
def delete_activity(item_id):

    owned('activities', item_id)

    with get_db() as db:
        db.execute(
            'DELETE FROM activities WHERE id=%s AND user_id=%s',
            (item_id, session['user_id'])
        )

    flash('Activity deleted.', 'success')
    return redirect(url_for('activities'))


# SMART FARMING SUGGESTIONS

@app.route('/suggestions', methods=['GET', 'POST'])
@login_required
def suggestions():

    result = None

    if request.method == 'POST':
        try:
            crop = request.form.get('crop', 'your crop').strip()
            temp = number('temperature', -20, 65, True)
            rain = number('rainfall', 0, 10000, True)
            moisture = number('moisture', 0, 100, True)
            ph = number('ph', 0, 14, True)
            humidity = number('humidity', 0, 100)

            tips = []

            if temp >= 35:
                tips.append(
                    'Heat stress risk: inspect plants during the day '
                    'and consider irrigation at cooler hours if needed.'
                )
            elif temp <= 15:
                tips.append(
                    'Cool conditions: inspect sensitive seedlings and '
                    'follow local crop-specific protection guidance.'
                )
            else:
                tips.append(
                    'Temperature entered. Compare it with the recommended '
                    'range for your crop variety and growth stage.'
                )

            if rain < 20:
                tips.append(
                    'Low recent rainfall: check root-zone moisture '
                    'before scheduling irrigation.'
                )
            elif rain > 100:
                tips.append(
                    'High recent rainfall: inspect field drainage '
                    'and watch for waterlogging.'
                )
            else:
                tips.append(
                    'Use soil moisture and crop stage to decide '
                    'whether additional irrigation is needed.'
                )

            if moisture < 30:
                tips.append(
                    'Soil moisture is low: check the soil near the '
                    'root zone; irrigate if appropriate for the crop.'
                )
            elif moisture > 70:
                tips.append(
                    'Soil moisture is high: avoid unnecessary irrigation '
                    'and check drainage.'
                )

            if ph < 5.5:
                tips.append(
                    'Soil is acidic by this screening range. Confirm '
                    'with a soil test before applying amendments.'
                )
            elif ph > 7.5:
                tips.append(
                    'Soil is alkaline by this screening range. Confirm '
                    'with a soil test and local agronomy advice.'
                )
            else:
                tips.append(
                    'pH is within a commonly suitable broad range '
                    'for many crops; ideal pH depends on crop and soil.'
                )

            if humidity is not None and humidity >= 85:
                tips.append(
                    'High humidity can favour some fungal diseases. '
                    'Scout leaves and follow locally approved guidance.'
                )

            tips.append(
                f'For {crop}, tailor fertilizer, pest control and '
                'irrigation to soil-test results, crop variety and '
                'growth stage. These rules are educational screening, '
                'not a diagnosis.'
            )

            result = {'crop': crop, 'tips': tips}

        except (ValueError, TypeError):
            flash(
                'Enter valid values. Check pH 0–14 and moisture/humidity 0–100%.',
                'danger'
            )

    return render_template('suggestions.html', result=result)


# PLANT PHOTO HEALTH CHECKER

def detect_image_type(data):
    """Check image file signatures instead of trusting its filename."""

    if data.startswith(b'\xff\xd8\xff'):
        return 'image/jpeg', '.jpg'

    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'image/png', '.png'

    if (
        len(data) >= 12
        and data.startswith(b'RIFF')
        and data[8:12] == b'WEBP'
    ):
        return 'image/webp', '.webp'

    return None, None


@app.route('/plant-health', methods=['GET', 'POST'])
@login_required
def plant_health():

    if request.method == 'POST':

        crop = request.form.get('crop', '').strip()
        notes = request.form.get('notes', '').strip()
        photo = request.files.get('photo')

        if not crop:
            flash('Please enter the crop name.', 'danger')
            return redirect(url_for('plant_health'))

        if not photo or not photo.filename:
            flash('Please select a plant photo.', 'danger')
            return redirect(url_for('plant_health'))

        image_data = photo.read()

        if not image_data:
            flash('The selected image is empty.', 'danger')
            return redirect(url_for('plant_health'))

        if len(image_data) > 5 * 1024 * 1024:
            flash('Image size must be less than 5 MB.', 'danger')
            return redirect(url_for('plant_health'))

        mime_type, extension = detect_image_type(image_data)

        if not mime_type:
            flash(
                'Please upload a valid JPG, PNG or WEBP image.',
                'danger'
            )
            return redirect(url_for('plant_health'))

        original_name = secure_filename(photo.filename)
        filename = original_name or ('plant-photo' + extension)

        with get_db() as db:
            db.execute(
                '''INSERT INTO plant_photos(
                    user_id,crop,filename,mime_type,image_data,notes
                )
                VALUES(%s,%s,%s,%s,%s,%s)''',
                (
                    session['user_id'],
                    crop,
                    filename,
                    mime_type,
                    image_data,
                    notes
                )
            )

        flash(
            'Plant photo uploaded successfully! '
            'You can view it below.',
            'success'
        )

        return redirect(url_for('plant_health'))

    with get_db() as db:
        photos = db.execute(
            '''SELECT id,crop,filename,mime_type,notes,created_at
            FROM plant_photos
            WHERE user_id=%s
            ORDER BY id DESC''',
            (session['user_id'],)
        ).fetchall()

    return render_template(
        'plant_health.html',
        photos=photos
    )


@app.route('/plant-photo/<int:photo_id>')
@login_required
def plant_photo(photo_id):

    with get_db() as db:
        photo = db.execute(
            '''SELECT image_data,mime_type,filename
            FROM plant_photos
            WHERE id=%s AND user_id=%s''',
            (photo_id, session['user_id'])
        ).fetchone()

    if not photo:
        abort(404)

    return send_file(
        io.BytesIO(bytes(photo['image_data'])),
        mimetype=photo['mime_type'],
        download_name=photo['filename'],
        as_attachment=False
    )


# EXPORT FARM RECORDS

@app.route('/export')
@login_required
def export():

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        'Farm', 'Location', 'Crop', 'Area acres',
        'Moisture %', 'Temperature C', 'Soil pH',
        'Rainfall mm', 'Notes', 'Created'
    ])

    with get_db() as db:
        rows = db.execute(
            'SELECT farm_name,location,crop,area,moisture,temperature,'
            'ph,rainfall,notes,created_at FROM farm_records '
            'WHERE user_id=%s ORDER BY id DESC',
            (session['user_id'],)
        ).fetchall()

    writer.writerows([list(r.values()) for r in rows])

    return Response(
        '\ufeff' + output.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={
            'Content-Disposition':
            'attachment; filename=agrismart_farm_records.csv'
        }
    )


# EXPORT MONITORING

@app.route('/export/monitoring')
@login_required
def export_monitoring():

    output = io.StringIO()
    writer = csv.writer(output)

    writer.writerow([
        'Farm', 'Crop', 'Date', 'Soil pH', 'N', 'P', 'K',
        'Moisture %', 'Soil temp C', 'Air temp C',
        'Humidity %', 'Rainfall mm', 'Wind km/h',
        'Weather', 'Growth stage', 'Plant health',
        'Leaf condition', 'Pest status',
        'Disease symptoms', 'Notes'
    ])

    with get_db() as db:
        rows = db.execute(
            'SELECT farm_name,crop,observed_on,soil_ph,nitrogen,'
            'phosphorus,potassium,moisture,soil_temp,air_temp,'
            'humidity,rainfall,wind_speed,weather,plant_stage,'
            'plant_health,leaf_condition,pest_status,disease_symptoms,'
            'notes FROM observations WHERE user_id=%s '
            'ORDER BY observed_on DESC',
            (session['user_id'],)
        ).fetchall()

    writer.writerows([list(r.values()) for r in rows])

    return Response(
        '\ufeff' + output.getvalue(),
        mimetype='text/csv; charset=utf-8',
        headers={
            'Content-Disposition':
            'attachment; filename=agrismart_monitoring.csv'
        }
    )


# HEALTH CHECK

@app.route('/health')
def health():
    return {'status': 'ok'}


# FILE SIZE ERROR

@app.errorhandler(413)
def too_large(error):
    flash('Upload is too large. Please select a smaller image.', 'danger')
    return redirect(url_for('plant_health'))


# INITIALIZE DATABASE

with app.app_context():
    init_db()


if __name__ == '__main__':
    app.run(debug=True)
