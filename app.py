
from flask import Flask, render_template, request, redirect, url_for, session, flash
import sqlite3
import os
import uuid
from datetime import date, datetime

from werkzeug.security import generate_password_hash, check_password_hash


app = Flask(__name__)
app.secret_key = "kaifuy_secret_key_2026"

DATABASE = "database.db"

# Настройки фотографий туристических туров
UPLOAD_FOLDER = os.path.join("static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024

os.makedirs(UPLOAD_FOLDER, exist_ok=True)


# Проверка формата фотографии
def allowed_file(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# Подключение к базе данных
def get_db_connection():
    connection = sqlite3.connect(DATABASE)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


# Создание таблиц и начальных данных
def create_database():
    connection = get_db_connection()

    connection.execute("""
        CREATE TABLE IF NOT EXISTS tour_operators (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            api_url TEXT
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS hotels (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            country TEXT NOT NULL,
            city TEXT NOT NULL,
            stars INTEGER,
            description TEXT
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            phone TEXT,
            role TEXT NOT NULL DEFAULT 'user'
        )
    """)

    # Создание тестового администратора
    admin = connection.execute(
        "SELECT id FROM users WHERE email = ?",
        ("admin@kaifuy.ru",)
    ).fetchone()

    if admin is None:
        connection.execute("""
            INSERT INTO users
            (full_name, email, password_hash, phone, role)
            VALUES (?, ?, ?, ?, ?)
        """, (
            "Администратор",
            "admin@kaifuy.ru",
            generate_password_hash("admin123"),
            "",
            "admin"
        ))

    connection.execute("""
        CREATE TABLE IF NOT EXISTS tours (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            operator_id INTEGER,
            hotel_id INTEGER,
            name TEXT NOT NULL,
            country TEXT NOT NULL,
            city TEXT NOT NULL,
            departure_date TEXT NOT NULL,
            return_date TEXT NOT NULL,
            price REAL NOT NULL,
            available_seats INTEGER NOT NULL,
            FOREIGN KEY (operator_id) REFERENCES tour_operators(id),
            FOREIGN KEY (hotel_id) REFERENCES hotels(id)
        )
    """)

    # Добавление описания и фотографии в существующую таблицу туров
    tour_columns = [
        column["name"]
        for column in connection.execute(
            "PRAGMA table_info(tours)"
        ).fetchall()
    ]

    if "description" not in tour_columns:
        connection.execute(
            "ALTER TABLE tours ADD COLUMN description TEXT"
        )

    if "image" not in tour_columns:
        connection.execute(
            "ALTER TABLE tours ADD COLUMN image TEXT"
        )

    connection.execute("""
        CREATE TABLE IF NOT EXISTS bookings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            tour_id INTEGER NOT NULL,
            manager_id INTEGER,
            booking_date TEXT NOT NULL,
            total_price REAL NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (tour_id) REFERENCES tours(id),
            FOREIGN KEY (manager_id) REFERENCES users(id)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS tourists (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL,
            full_name TEXT NOT NULL,
            birth_date TEXT NOT NULL,
            passport_number TEXT NOT NULL,
            passport_expiry TEXT NOT NULL,
            FOREIGN KEY (booking_id) REFERENCES bookings(id)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            payment_method TEXT NOT NULL,
            transaction_id TEXT UNIQUE,
            status TEXT NOT NULL,
            paid_at TEXT,
            FOREIGN KEY (booking_id) REFERENCES bookings(id)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS contracts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL UNIQUE,
            contract_number TEXT NOT NULL,
            file_path TEXT,
            created_at TEXT NOT NULL,
            status TEXT NOT NULL,
            FOREIGN KEY (booking_id) REFERENCES bookings(id)
        )
    """)

    connection.execute("""
        CREATE TABLE IF NOT EXISTS travel_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            booking_id INTEGER NOT NULL,
            document_type TEXT NOT NULL,
            file_path TEXT NOT NULL,
            status TEXT NOT NULL,
            updated_at TEXT,
            FOREIGN KEY (booking_id) REFERENCES bookings(id)
        )
    """)

    # Добавление тестовых данных
    count = connection.execute(
        "SELECT COUNT(*) FROM tours"
    ).fetchone()[0]

    if count == 0:
        operator = connection.execute(
            "SELECT id FROM tour_operators LIMIT 1"
        ).fetchone()

        if operator is None:
            cursor = connection.execute("""
                INSERT INTO tour_operators (name)
                VALUES ('Кайфуй Тур')
            """)
            operator_id = cursor.lastrowid
        else:
            operator_id = operator["id"]

        connection.execute("""
            INSERT INTO hotels (name, country, city, stars, description)
            VALUES
            ('Sunrise Resort', 'Турция', 'Анталья', 5,
             'Комфортабельный отель у моря'),
            ('Palm Beach Hotel', 'Египет', 'Хургада', 4,
             'Отель с бассейном и пляжем'),
            ('Blue Sea Resort', 'ОАЭ', 'Дубай', 5,
             'Современный отель рядом с морем')
        """)

        connection.execute("""
            INSERT INTO tours
            (operator_id, hotel_id, name, country, city,
             departure_date, return_date, price, available_seats)
            VALUES
            (?, 1, 'Отдых в Анталье', 'Турция', 'Анталья',
             '2027-06-10', '2027-06-20', 85000, 12),

            (?, 2, 'Путешествие в Хургаду', 'Египет', 'Хургада',
             '2027-07-05', '2027-07-15', 72000, 8),

            (?, 3, 'Каникулы в Дубае', 'ОАЭ', 'Дубай',
             '2027-08-01', '2027-08-10', 110000, 10)
        """, (operator_id, operator_id, operator_id))

    connection.commit()
    connection.close()


# Главная страница и фильтрация туров
@app.route("/")
def index():
    search = request.args.get("search", "").strip()
    country = request.args.get("country", "")
    city = request.args.get("city", "")
    min_price = request.args.get("min_price", "").strip()
    max_price = request.args.get("max_price", "").strip()
    availability = request.args.get("availability", "")

    connection = get_db_connection()

    conditions = []
    params = []

    # Поиск по названию тура, стране, городу и отелю
    if search:
        conditions.append("""
            (
                tours.name LIKE ?
                OR tours.country LIKE ?
                OR tours.city LIKE ?
                OR hotels.name LIKE ?
            )
        """)

        search_value = f"%{search}%"
        params.extend([
            search_value,
            search_value,
            search_value,
            search_value
        ])

    # Фильтр по стране
    if country:
        conditions.append("tours.country = ?")
        params.append(country)

    # Фильтр по городу
    if city:
        conditions.append("tours.city = ?")
        params.append(city)

    # Минимальная цена
    if min_price:
        try:
            conditions.append("tours.price >= ?")
            params.append(float(min_price))
        except ValueError:
            min_price = ""

    # Максимальная цена
    if max_price:
        try:
            conditions.append("tours.price <= ?")
            params.append(float(max_price))
        except ValueError:
            max_price = ""

    # Наличие свободных мест
    if availability == "available":
        conditions.append("tours.available_seats > 0")
    elif availability == "unavailable":
        conditions.append("tours.available_seats = 0")

    query = """
        SELECT
            tours.*,
            hotels.name AS hotel_name,
            hotels.stars AS hotel_stars
        FROM tours
        LEFT JOIN hotels ON tours.hotel_id = hotels.id
    """

    if conditions:
        query += " WHERE " + " AND ".join(conditions)

    query += " ORDER BY tours.id DESC"

    tours = connection.execute(query, params).fetchall()

    # Получаем список стран и городов для фильтров
    countries = connection.execute("""
        SELECT DISTINCT country
        FROM tours
        ORDER BY country
    """).fetchall()

    cities = connection.execute("""
        SELECT DISTINCT city
        FROM tours
        ORDER BY city
    """).fetchall()

    connection.close()

    return render_template(
        "index.html",
        tours=tours,
        search=search,
        countries=countries,
        cities=cities,
        selected_country=country,
        selected_city=city,
        min_price=min_price,
        max_price=max_price,
        availability=availability
    )


# Регистрация
@app.route("/register", methods=["GET", "POST"])
def register():
    error = ""

    if request.method == "POST":
        full_name = request.form["full_name"].strip()
        email = request.form["email"].strip().lower()
        phone = request.form["phone"].strip()
        password = request.form["password"]
        password_confirm = request.form["password_confirm"]

        if not full_name or not email or not password:
            error = "Заполните обязательные поля."

        elif len(password) < 6:
            error = "Пароль должен содержать минимум 6 символов."

        elif password != password_confirm:
            error = "Пароли не совпадают."

        else:
            password_hash = generate_password_hash(password)
            connection = get_db_connection()

            try:
                connection.execute("""
                    INSERT INTO users
                    (full_name, email, password_hash, phone, role)
                    VALUES (?, ?, ?, ?, 'user')
                """, (full_name, email, password_hash, phone))

                connection.commit()
                connection.close()

                return redirect(url_for("login"))

            except sqlite3.IntegrityError:
                connection.close()
                error = "Пользователь с такой почтой уже существует."

    return render_template("register.html", error=error)


# Вход
@app.route("/login", methods=["GET", "POST"])
def login():
    error = ""

    if request.method == "POST":
        email = request.form["email"].strip().lower()
        password = request.form["password"]

        connection = get_db_connection()

        user = connection.execute("""
            SELECT * FROM users WHERE email = ?
        """, (email,)).fetchone()

        connection.close()

        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["full_name"] = user["full_name"]
            session["role"] = user["role"]

            return redirect(url_for("index"))

        error = "Неверная почта или пароль."

    return render_template("login.html", error=error)


# Выход
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("index"))


# Подробная страница тура
@app.route("/tour/<int:tour_id>")
def tour_detail(tour_id):
    connection = get_db_connection()

    tour = connection.execute("""
        SELECT
            tours.*,
            hotels.name AS hotel_name,
            hotels.stars AS hotel_stars,
            hotels.description AS hotel_description
        FROM tours
        LEFT JOIN hotels ON tours.hotel_id = hotels.id
        WHERE tours.id = ?
    """, (tour_id,)).fetchone()

    connection.close()

    if tour is None:
        return "Тур не найден", 404

    return render_template("tour.html", tour=tour)


# Оформление бронирования
@app.route("/book/<int:tour_id>", methods=["POST"])
def book_tour(tour_id):
    if "user_id" not in session:
        return redirect(url_for("login"))

    full_name = request.form["full_name"].strip()
    birth_date = request.form["birth_date"]
    passport_number = request.form["passport_number"].strip()
    passport_expiry = request.form["passport_expiry"]

    if not full_name or not birth_date or not passport_number or not passport_expiry:
        flash("Заполните все данные туриста.")
        return redirect(url_for("tour_detail", tour_id=tour_id))

    try:
        datetime.strptime(birth_date, "%Y-%m-%d")
        datetime.strptime(passport_expiry, "%Y-%m-%d")
    except ValueError:
        flash("Проверьте правильность дат.")
        return redirect(url_for("tour_detail", tour_id=tour_id))

    connection = get_db_connection()

    try:
        connection.execute("BEGIN IMMEDIATE")

        tour = connection.execute("""
            SELECT * FROM tours WHERE id = ?
        """, (tour_id,)).fetchone()

        if tour is None:
            connection.rollback()
            return "Тур не найден", 404

        if tour["available_seats"] < 1:
            connection.rollback()
            flash("К сожалению, свободных мест больше нет.")
            return redirect(url_for("tour_detail", tour_id=tour_id))

        cursor = connection.execute("""
            INSERT INTO bookings
            (user_id, tour_id, booking_date, total_price, status)
            VALUES (?, ?, ?, ?, ?)
        """, (
            session["user_id"],
            tour_id,
            date.today().isoformat(),
            tour["price"],
            "Новая"
        ))

        booking_id = cursor.lastrowid

        connection.execute("""
            INSERT INTO tourists
            (booking_id, full_name, birth_date,
             passport_number, passport_expiry)
            VALUES (?, ?, ?, ?, ?)
        """, (
            booking_id,
            full_name,
            birth_date,
            passport_number,
            passport_expiry
        ))

        connection.execute("""
            UPDATE tours
            SET available_seats = available_seats - 1
            WHERE id = ? AND available_seats > 0
        """, (tour_id,))

        connection.commit()
        flash("Бронирование успешно оформлено!")

    except sqlite3.Error:
        connection.rollback()
        flash("Не удалось оформить бронирование. Попробуйте ещё раз.")

    finally:
        connection.close()

    return redirect(url_for("tour_detail", tour_id=tour_id))


# Мои бронирования
@app.route("/my-bookings")
def my_bookings():
    if "user_id" not in session:
        return redirect(url_for("login"))

    connection = get_db_connection()

    bookings = connection.execute("""
        SELECT
            bookings.id AS booking_id,
            bookings.booking_date,
            bookings.total_price,
            bookings.status,
            tours.name AS tour_name,
            tours.country,
            tours.city,
            tours.departure_date,
            tours.return_date,
            hotels.name AS hotel_name,
            tourists.full_name AS tourist_name
        FROM bookings
        JOIN tours ON bookings.tour_id = tours.id
        LEFT JOIN hotels ON tours.hotel_id = hotels.id
        LEFT JOIN tourists ON bookings.id = tourists.booking_id
        WHERE bookings.user_id = ?
        ORDER BY bookings.id DESC
    """, (session["user_id"],)).fetchall()

    connection.close()

    return render_template("my_bookings.html", bookings=bookings)


# Проверка прав администратора
def is_admin():
    return session.get("role") == "admin"


# Главная страница администратора
@app.route("/admin")
def admin_panel():
    if not is_admin():
        return redirect(url_for("index"))

    connection = get_db_connection()

    # Получаем все туры
    tours = connection.execute("""
        SELECT
            tours.*,
            hotels.name AS hotel_name
        FROM tours
        LEFT JOIN hotels ON tours.hotel_id = hotels.id
        ORDER BY tours.id DESC
    """).fetchall()

    # Получаем все отели
    hotels = connection.execute(
        "SELECT * FROM hotels"
    ).fetchall()

    # Получаем все бронирования пользователей
    bookings = connection.execute("""
        SELECT
            bookings.id,
            users.full_name AS client_name,
            tours.name AS tour_name,
            bookings.booking_date,
            bookings.total_price,
            bookings.status
        FROM bookings
        JOIN users ON bookings.user_id = users.id
        JOIN tours ON bookings.tour_id = tours.id
        ORDER BY bookings.id DESC
    """).fetchall()

    connection.close()

    return render_template(
        "admin.html",
        tours=tours,
        hotels=hotels,
        bookings=bookings,
        edit_tour=None
    )


# Добавление нового тура
@app.route("/admin/add", methods=["POST"])
def add_tour():
    if not is_admin():
        return redirect(url_for("index"))

    connection = get_db_connection()

    hotel_name = request.form["hotel_name"].strip()
    country = request.form["country"].strip()
    city = request.form["city"].strip()
    description = request.form.get("description", "").strip()

    # Проверяем, существует ли такой отель
    hotel = connection.execute("""
        SELECT id FROM hotels
        WHERE name = ? AND country = ? AND city = ?
    """, (hotel_name, country, city)).fetchone()

    # Если отеля нет, добавляем его
    if hotel is None:
        cursor = connection.execute("""
            INSERT INTO hotels (name, country, city)
            VALUES (?, ?, ?)
        """, (hotel_name, country, city))

        hotel_id = cursor.lastrowid
    else:
        hotel_id = hotel["id"]

    # Получаем фотографию из формы
    image = None
    image_file = request.files.get("image")

    if image_file and image_file.filename:
        if not allowed_file(image_file.filename):
            connection.close()
            flash("Можно загружать только JPG, JPEG, PNG или WEBP.")
            return redirect(url_for("admin_panel"))

        extension = image_file.filename.rsplit(".", 1)[1].lower()
        image = f"{uuid.uuid4().hex}.{extension}"

        image_file.save(
            os.path.join(app.config["UPLOAD_FOLDER"], image)
        )

    # Получаем идентификатор туроператора
    operator = connection.execute(
        "SELECT id FROM tour_operators LIMIT 1"
    ).fetchone()

    operator_id = operator["id"] if operator else None

    connection.execute("""
        INSERT INTO tours
        (operator_id, hotel_id, name, country, city,
         departure_date, return_date, price, available_seats,
         description, image)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        operator_id,
        hotel_id,
        request.form["name"],
        country,
        city,
        request.form["departure_date"],
        request.form["return_date"],
        request.form["price"],
        request.form["available_seats"],
        description,
        image
    ))

    connection.commit()
    connection.close()

    flash("Тур успешно добавлен!")
    return redirect(url_for("admin_panel"))


# Редактирование тура
@app.route("/admin/edit/<int:tour_id>", methods=["GET", "POST"])
def edit_tour(tour_id):
    if not is_admin():
        return redirect(url_for("index"))

    connection = get_db_connection()

    if request.method == "POST":
        hotel_name = request.form["hotel_name"].strip()
        country = request.form["country"].strip()
        city = request.form["city"].strip()
        description = request.form.get("description", "").strip()

        # Проверяем наличие отеля
        hotel = connection.execute("""
            SELECT id FROM hotels
            WHERE name = ? AND country = ? AND city = ?
        """, (hotel_name, country, city)).fetchone()

        # Создаём отель, если его ещё нет
        if hotel is None:
            cursor = connection.execute("""
                INSERT INTO hotels (name, country, city)
                VALUES (?, ?, ?)
            """, (hotel_name, country, city))

            hotel_id = cursor.lastrowid
        else:
            hotel_id = hotel["id"]

        # Получаем текущую фотографию тура
        tour = connection.execute(
            "SELECT image FROM tours WHERE id = ?",
            (tour_id,)
        ).fetchone()

        if tour is None:
            connection.close()
            return "Тур не найден", 404

        image = tour["image"]

        # Проверяем, загрузил ли администратор новую фотографию
        image_file = request.files.get("image")

        if image_file and image_file.filename:
            if not allowed_file(image_file.filename):
                connection.close()
                flash("Можно загружать только JPG, JPEG, PNG или WEBP.")
                return redirect(url_for("edit_tour", tour_id=tour_id))

            extension = image_file.filename.rsplit(".", 1)[1].lower()
            new_image = f"{uuid.uuid4().hex}.{extension}"

            image_file.save(
                os.path.join(app.config["UPLOAD_FOLDER"], new_image)
            )

            # Удаляем предыдущую фотографию
            if image:
                old_path = os.path.join(
                    app.config["UPLOAD_FOLDER"],
                    image
                )

                if os.path.isfile(old_path):
                    os.remove(old_path)

            image = new_image

        connection.execute("""
            UPDATE tours
            SET hotel_id = ?,
                name = ?,
                country = ?,
                city = ?,
                departure_date = ?,
                return_date = ?,
                price = ?,
                available_seats = ?,
                description = ?,
                image = ?
            WHERE id = ?
        """, (
            hotel_id,
            request.form["name"],
            country,
            city,
            request.form["departure_date"],
            request.form["return_date"],
            request.form["price"],
            request.form["available_seats"],
            description,
            image,
            tour_id
        ))

        connection.commit()
        connection.close()

        flash("Информация о туре обновлена!")
        return redirect(url_for("admin_panel"))

    # Получаем информацию о выбранном туре
    tour = connection.execute("""
        SELECT
            tours.*,
            hotels.name AS hotel_name
        FROM tours
        LEFT JOIN hotels ON tours.hotel_id = hotels.id
        WHERE tours.id = ?
    """, (tour_id,)).fetchone()

    tours = connection.execute("""
        SELECT
            tours.*,
            hotels.name AS hotel_name
        FROM tours
        LEFT JOIN hotels ON tours.hotel_id = hotels.id
        ORDER BY tours.id DESC
    """).fetchall()

    connection.close()

    if tour is None:
        return "Тур не найден", 404

    return render_template(
        "admin.html",
        tours=tours,
        hotels=[],
        edit_tour=tour,
        edit_hotel_name=tour["hotel_name"] or ""
    )


# Удаление тура
@app.route("/admin/delete/<int:tour_id>", methods=["POST"])
def delete_tour(tour_id):
    if not is_admin():
        return redirect(url_for("index"))

    connection = get_db_connection()

    # Не удаляем тур, если по нему уже есть бронирования
    booking = connection.execute(
        "SELECT id FROM bookings WHERE tour_id = ?",
        (tour_id,)
    ).fetchone()

    if booking:
        connection.close()
        flash("Нельзя удалить тур, по которому уже есть бронирования.")
        return redirect(url_for("admin_panel"))

    # Получаем имя фотографии перед удалением тура
    tour = connection.execute(
        "SELECT image FROM tours WHERE id = ?",
        (tour_id,)
    ).fetchone()

    if tour is None:
        connection.close()
        flash("Тур не найден.")
        return redirect(url_for("admin_panel"))

    connection.execute(
        "DELETE FROM tours WHERE id = ?",
        (tour_id,)
    )

    connection.commit()
    connection.close()

    # Удаляем фотографию тура с диска
    if tour["image"]:
        image_path = os.path.join(
            app.config["UPLOAD_FOLDER"],
            tour["image"]
        )

        if os.path.isfile(image_path):
            os.remove(image_path)

    flash("Тур удалён.")
    return redirect(url_for("admin_panel"))


# Просмотр всех бронирований
@app.route("/admin/bookings")
def admin_bookings():
    if not is_admin():
        return redirect(url_for("index"))

    connection = get_db_connection()

    bookings = connection.execute("""
        SELECT
            bookings.id AS booking_id,
            bookings.booking_date,
            bookings.total_price,
            bookings.status,
            users.full_name AS user_name,
            users.email AS user_email,
            tours.name AS tour_name,
            tours.country,
            tours.city,
            tourists.full_name AS tourist_name
        FROM bookings
        JOIN users ON bookings.user_id = users.id
        JOIN tours ON bookings.tour_id = tours.id
        LEFT JOIN tourists ON bookings.id = tourists.booking_id
        ORDER BY bookings.id DESC
    """).fetchall()

    connection.close()

    return render_template(
        "admin_bookings.html",
        bookings=bookings
    )


# Изменение статуса бронирования
@app.route("/admin/bookings/<int:booking_id>/status", methods=["POST"])
def update_booking_status(booking_id):
    if not is_admin():
        return redirect(url_for("index"))

    allowed_statuses = ("Новая", "Подтверждена", "Отменена")
    new_status = request.form.get("status", "")

    if new_status not in allowed_statuses:
        flash("Выбран неизвестный статус.")
        return redirect(url_for("admin_bookings"))

    connection = get_db_connection()

    booking = connection.execute(
        "SELECT id FROM bookings WHERE id = ?",
        (booking_id,)
    ).fetchone()

    if booking is None:
        connection.close()
        flash("Бронирование не найдено.")
        return redirect(url_for("admin_bookings"))

    connection.execute(
        "UPDATE bookings SET status = ? WHERE id = ?",
        (new_status, booking_id)
    )

    connection.commit()
    connection.close()

    flash("Статус бронирования обновлён.")
    return redirect(url_for("admin_bookings"))


# Запуск приложения
if __name__ == "__main__":
    create_database()
    app.run(debug=True)
