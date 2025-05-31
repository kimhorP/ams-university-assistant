import psycopg2
import os
from dotenv import load_dotenv

load_dotenv()

class DBClient:
    def __init__(self):
       
        self.conn = psycopg2.connect(os.getenv("POSTGRES_URL"))

    def get_documents_by_category_and_subtype(self, category, sub_type):
        with self.conn.cursor() as cur:
            cur.execute("""
                SELECT file_name, file_path 
                FROM documents 
                WHERE category = %s AND sub_type = %s
            """, (category, sub_type))
            rows = cur.fetchall()
            return [{"file_name": r[0], "file_path": r[1]} for r in rows]

    
    def get_documents(self, category, sub_type):
        return self.get_documents_by_category_and_subtype(category, sub_type)
