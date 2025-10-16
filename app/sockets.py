from app import socketio
from flask_socketio import emit, join_room

@socketio.on('connect')
def handle_connect():
    print('Client connected')

@socketio.on('join')
def handle_join(data):
    room = data['room']
    join_room(room)
    print(f'Client joined room: {room}')

@socketio.on('disconnect')
def handle_disconnect():
    print('Client disconnected')
