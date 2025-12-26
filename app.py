from flask import Flask, render_template, request, redirect, url_for, session
from werkzeug.utils import secure_filename
from src.helper import download_hugging_face_embeddings
from langchain_pinecone import PineconeVectorStore
from langchain.chains import create_retrieval_chain
from langchain.chains.combine_documents import create_stuff_documents_chain
from langchain.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_groq import ChatGroq
from dotenv import load_dotenv
from src.prompt import system_prompt
from src.image_analyzer import analyze_image
import os
from flask import url_for
import psycopg2
from psycopg2 import Error

app = Flask(__name__, template_folder="templates", static_folder="static")
app.secret_key = 'your_secret_key'
app.config['UPLOAD_FOLDER'] = 'static/uploads/'
os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)

load_dotenv()

PINECONE_API_KEY = os.getenv("PINECONE_API_KEY")

embeddings = download_hugging_face_embeddings()
index_name = "medicalbot"

docsearch = PineconeVectorStore.from_existing_index(
    index_name=index_name,
    embedding=embeddings
)
retriever = docsearch.as_retriever(search_type="similarity", search_kwargs={"k": 3})

llm = ChatGroq(
    temperature=0,
    model_name="llama-3.1-8b-instant",
    api_key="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",
)
if isinstance(system_prompt, str):
    system_prompt = ChatPromptTemplate.from_template(system_prompt)

question_answer_chain = create_stuff_documents_chain(llm, system_prompt)
rag_chain = create_retrieval_chain(retriever, question_answer_chain)

DB_CONFIG = {
    'dbname': os.getenv("DB_NAME"),
    'user': os.getenv("DB_USER"),
    'password': os.getenv("DB_PASSWORD"),
    'host': os.getenv("DB_HOST"),
    'port': os.getenv("DB_PORT")
}

def get_db_connection():
    try:
        return psycopg2.connect(**DB_CONFIG)
    except Error as e:
        print(f"Error connecting to PostgreSQL: {e}")
        return None



def get_user_details(username):
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT username, email, mobile, blood_group, age, gender, height, weight, profile_image
            FROM users
            WHERE username = %s
        """, (username,))
        row = cursor.fetchone()
        cursor.close()
        conn.close()

        if row:
            profile_image = row[8]
            # Fallback to default image if none is uploaded
            profile_image_url = url_for('static', filename=f"uploads/{profile_image}") if profile_image else url_for('static', filename="default.jpg")

            return {
                'username': row[0],
                'email': row[1],
                'mobile': row[2],
                'blood_group': row[3],
                'age': row[4],
                'gender': row[5],
                'height': row[6],
                'weight': row[7],
                'profile_image': profile_image_url
            }
    return None


@app.route('/')
def index():
    if 'username' not in session:
        return redirect(url_for('login'))
    return redirect(url_for('dashboard'))

@app.route('/chat')
def chat_page():
    if 'username' not in session:
        return redirect(url_for('login'))
    return render_template('chat.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        form = request.form
        profile_image = request.files['profile_image']
        if profile_image:
            filename = secure_filename(profile_image.filename)
            filepath = os.path.join(app.config['UPLOAD_FOLDER'], filename)
            profile_image.save(filepath)
        else:
            filename = None

        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute("""
                INSERT INTO users (username, email, mobile, blood_group, age, gender, password, height, weight, profile_image)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """, (form['username'], form['email'], form['mobile'], form['blood_group'], form['age'], form['gender'], form['password'], form['height'], form['weight'], filename))
            conn.commit()
            cursor.close()
            conn.close()
            return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']
        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM users WHERE username = %s AND password = %s", (username, password))
            user = cursor.fetchone()
            cursor.close()
            conn.close()
            if user:
                session['username'] = username
                return redirect(url_for('index'))
            else:
                error = "Invalid username or password"
                return render_template('login.html', error=error)
    return render_template('login.html')

@app.route('/logout')
def logout():
    session.pop('username', None)
    return redirect(url_for('login'))

@app.route('/image_analyzer', methods=['GET', 'POST'])
def image_analyzer_page():
    if 'username' not in session:
        return redirect(url_for('login'))
    result = None
    if request.method == 'POST':
        image = request.files.get('image')
        query = request.form.get('query', 'Analyze this image')
        if image:
            result = analyze_image(image, query)
    return render_template('index.html', result=result)

@app.route("/get", methods=["GET", "POST"])
def chat():
    if 'username' not in session:
        return redirect(url_for('login'))
    msg = request.form["msg"]
    response = rag_chain.invoke({"input": msg})
    return str(response["answer"])

@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'username' not in session:
        return redirect(url_for('login'))
    
    username = session['username']
    
    if request.method == 'POST':
        form = request.form

        update_query = """
            UPDATE users 
            SET email = %s, mobile = %s
            WHERE username = %s
        """
        params = (form['email'], form['mobile'], username)

        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            cursor.execute(update_query, params)
            conn.commit()
            cursor.close()
            conn.close()
        
        return redirect(url_for('profile'))

    user = get_user_details(username)
    return render_template('profile.html', user=user)

@app.route('/dashboard')
def dashboard():
    if 'username' not in session:
        return redirect(url_for('login'))
    user = get_user_details(session['username'])
    return render_template('dashboard.html', user=user)

if __name__ == '__main__':
    app.run(host="0.0.0.0", port=8080, debug=True)
