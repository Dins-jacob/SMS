# app/db.py
from pymongo import MongoClient

mongo_uri = 'mongodb+srv://antonthomas:antonthomas@cluster0.dc87twj.mongodb.net/sms?retryWrites=true&w=majority&appName=Cluster0'
client = MongoClient(mongo_uri)
db = client.sms
users_collection = db.users
teacher_collection=db.teacher_data
home_collection=db.home_data
parent_collection=db.parent_data