import string
import time
from flask import Flask, render_template, request, redirect, url_for, jsonify, make_response
from flask_socketio import SocketIO, join_room, leave_room, emit, disconnect
from flask_sqlalchemy import SQLAlchemy
from flask_jwt_extended import create_access_token, jwt_required, JWTManager, get_jwt_identity
from flask_bcrypt import Bcrypt
import jwt as pyjwt
import random
from functools import wraps
from datetime import timedelta

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///mafia.db'
app.config['JWT_SECRET_KEY'] = 'super-secret'
app.config['JWT_ACCESS_TOKEN_EXPIRES'] = timedelta(hours=12)  # 12 hours expiry
db = SQLAlchemy(app)
bcrypt = Bcrypt(app)
jwt = JWTManager(app)
socketio = SocketIO(app, cors_allowed_origins="*", logger=True, engineio_logger=True)

# HELPER FUNCTIONS
def check_authentication():
    """Check if user is authenticated"""
    token_cookie = request.cookies.get('jwt_token')
    if not token_cookie:
        return None
    
    try:
        decoded_token = pyjwt.decode(
            token_cookie, 
            app.config['JWT_SECRET_KEY'], 
            algorithms=['HS256'],
            options={"verify_sub": False}
        )
        user_id = int(decoded_token['sub'])
        return User.query.get(user_id)
    except:
        return None

def require_auth(f):
    """Decorator to require authentication"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = check_authentication()
        if not user:
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorated_function

def redirect_if_authenticated(f):
    """Decorator to redirect if already authenticated"""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        user = check_authentication()
        if user:
            return redirect(url_for('lobby'))
        return f(*args, **kwargs)
    return decorated_function

# MODELS
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(128))
    players = db.relationship('Player', backref='user', lazy=True)

class Game(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(4), unique=True, nullable=False)
    players = db.relationship('Player', backref='game', lazy=True)
    min_players = db.Column(db.Integer, default=3)
    max_players = db.Column(db.Integer, default=10)  # Maximum players allowed in the game
    round_time = db.Column(db.Integer, default=300)
    break_time = db.Column(db.Integer, default=10)  # Break time between phases in seconds
    state = db.Column(db.String(20), default='lobby')  # lobby, playing, day, night, break, finished
    current_phase = db.Column(db.String(20), default='lobby')  # lobby, day, night, break, finished
    phase_end_time = db.Column(db.DateTime)  # When current phase ends
    day_number = db.Column(db.Integer, default=1)
    round_number = db.Column(db.Integer, default=1)  # Track current round within phase
    winner = db.Column(db.String(20))  # mafia, citizens, or None
    restart_flag = db.Column(db.Boolean, default=False)  # Flag to indicate game is being restarted
    is_public = db.Column(db.Boolean, default=True)  # Whether the room is publicly discoverable
    last_eliminated_role = db.Column(db.String(20))  # Track the role of the last player eliminated during day phase
    next_phase = db.Column(db.String(20))  # Track what phase comes after break

class Player(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=True)
    sid = db.Column(db.String(100))
    is_admin = db.Column(db.Boolean, default=False)
    role = db.Column(db.String(20), default='unassigned')
    is_alive = db.Column(db.Boolean, default=True)
    votes = db.Column(db.Integer, default=0)
    color = db.Column(db.String(7))  # Store hex color code

class ChatMessage(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    timestamp = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    # Relationships
    game = db.relationship('Game', backref='chat_messages')
    user = db.relationship('User', backref='chat_messages')

class Vote(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)
    voter_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=False)
    target_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=False)
    phase = db.Column(db.String(20), nullable=False)  # 'day' or 'night'
    timestamp = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    # Relationships
    game = db.relationship('Game', backref='votes')
    voter = db.relationship('Player', foreign_keys=[voter_id], backref='votes_cast')
    target = db.relationship('Player', foreign_keys=[target_id], backref='votes_received')

class Investigation(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)
    sheriff_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=False)
    target_id = db.Column(db.Integer, db.ForeignKey('player.id'), nullable=False)
    result = db.Column(db.String(20), nullable=False)  # 'innocent' or 'suspicious'
    night_number = db.Column(db.Integer, nullable=False)
    timestamp = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    # Relationships
    game = db.relationship('Game', backref='investigations')
    sheriff = db.relationship('Player', foreign_keys=[sheriff_id], backref='investigations_made')
    target = db.relationship('Player', foreign_keys=[target_id], backref='investigations_received')

class BannedUser(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    game_id = db.Column(db.Integer, db.ForeignKey('game.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    banned_by_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    timestamp = db.Column(db.DateTime, default=db.func.current_timestamp())
    
    # Relationships
    game = db.relationship('Game', backref='banned_users')
    user = db.relationship('User', foreign_keys=[user_id], backref='games_banned_from')
    banned_by = db.relationship('User', foreign_keys=[banned_by_id], backref='users_banned')

# GAME HELPER FUNCTIONS
def generate_game_code():
    return ''.join(random.choices(string.ascii_uppercase + string.digits, k=4))

def generate_random_color():
    """Generate a random hex color code"""
    colors = [
        '#FF6B6B', '#4ECDC4', '#45B7D1', '#96CEB4', '#FFEAA7',
        '#DDA0DD', '#98D8C8', '#F7DC6F', '#BB8FCE', '#85C1E9',
        '#F8C471', '#82E0AA', '#F1948A', '#85C1E9', '#D7BDE2',
        '#A3E4D7', '#F9E79F', '#D5A6BD', '#AED6F1', '#A9DFBF',
        '#F5B7B1', '#D2B4DE', '#AED6F1', '#A9CCE3', '#D5DBDB'
    ]
    return random.choice(colors)

def get_username_from_email(email):
    """Extract username from email (part before @)"""
    return email.split('@')[0] if '@' in email else email

# HTTP ROUTES
@app.route('/')
@redirect_if_authenticated
def index():
    return render_template('index.html')

@app.route('/register', methods=['GET', 'POST'])
@redirect_if_authenticated
def register():
    if request.method == 'POST':
        email = request.form['email']
        password = request.form['password']
        if User.query.filter_by(email=email).first():
            return 'Email already registered', 400
        password_hash = bcrypt.generate_password_hash(password).decode('utf-8')
        new_user = User(email=email, password_hash=password_hash)
        db.session.add(new_user)
        db.session.commit()
        return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
@redirect_if_authenticated
def login():
    if request.method == 'POST':
        email = request.form.get('email')
        password = request.form.get('password')
        user = User.query.filter_by(email=email).first()
        if user and bcrypt.check_password_hash(user.password_hash, password):
            access_token = create_access_token(identity=user.id)
            response = make_response(redirect(url_for('lobby')))
            response.set_cookie('jwt_token', access_token)
            return response
        return 'Invalid credentials', 401
    return render_template('login.html')

@app.route('/logout')
@require_auth  
def logout():
    response = make_response(redirect(url_for('login')))
    response.set_cookie('jwt_token', '', expires=0)  # Clear the JWT cookie
    return response

@app.route('/lobby')
@require_auth
def lobby():
    return render_template('lobby.html')

@app.route('/api/public-rooms')
@require_auth
def get_public_rooms():
    """Get list of public rooms available for joining"""
    # Get current user to exclude their own games
    current_user = check_authentication()
    if not current_user:
        return jsonify({'error': 'Authentication required'}), 401
    
    # Find current user's player record
    current_player = Player.query.filter_by(user_id=current_user.id).first()
    current_game_id = current_player.game_id if current_player else None
    
    # Get public games in lobby state (not including user's current game)
    public_games = Game.query.filter(
        Game.is_public == True,
        Game.state == 'lobby',
        Game.id != current_game_id if current_game_id else True
    ).all()
    
    rooms_data = []
    for game in public_games:
        # Get player count
        player_count = Player.query.filter_by(game_id=game.id).count()
        
        # Get admin name
        admin_player = Player.query.filter_by(game_id=game.id, is_admin=True).first()
        admin_name = admin_player.user.email if admin_player and admin_player.user else 'Unknown'
        
        rooms_data.append({
            'code': game.code,
            'player_count': player_count,
            'max_players': game.max_players,
            'min_players': game.min_players,
            'admin': admin_name,
            'round_time': game.round_time,
            'break_time': game.break_time
        })
    
    return jsonify({'rooms': rooms_data})

@app.route('/game/<code>')
@require_auth
def game_view(code):
    game = Game.query.filter_by(code=code).first()
    if not game:
        return redirect(url_for('lobby'))
    
    # Get current user from cookie
    current_user = check_authentication()
    
    # Get players in the game for initial page load
    players_in_game = Player.query.filter_by(game_id=game.id).all()
    player_list = [{
        'name': p.user.email,
        'is_admin': p.is_admin,
        'is_alive': p.is_alive,
        'role': p.role if game.state != 'lobby' else 'unassigned'
    } for p in players_in_game if p.user]
    
    return render_template('game.html', code=code, players=player_list, current_user=current_user)

@app.route('/game/<code>/settings')
@require_auth
def settings(code):
    game = Game.query.filter_by(code=code).first()
    if not game:
        return redirect(url_for('lobby'))
    return render_template('settings.html', code=code, game=game)

@app.route('/test-socketio')
@require_auth
def test_socketio():
    return render_template('socketio_test.html')

@socketio.on('connect')
def on_connect(auth=None):
    print(f"Socket.IO connection attempt from {request.sid}")
    print(f"Auth data: {auth}")
    
    if not auth:
        print("No auth data provided")
        disconnect()
        return
    
    try:
        token = auth.get('token')
        if not token:
            print("No token in auth data")
            disconnect()
            return
            
        print(f"Attempting to decode token: {token[:20]}...")
        
        try:
            # Decode the JWT token to get user_id
            # Set options to ignore subject validation since Flask-JWT-Extended uses integers
            decoded_token = pyjwt.decode(
                token, 
                app.config['JWT_SECRET_KEY'], 
                algorithms=['HS256'],
                options={"verify_sub": False}
            )
            user_id = int(decoded_token['sub'])
            print(f"Token decoded successfully. User ID: {user_id}")
        except (pyjwt.InvalidTokenError, ValueError) as e:
            print(f"Invalid token: {e}")
            disconnect()
            return
        
        player = Player.query.filter_by(user_id=user_id).first()
        if not player:
            print(f"Creating new player for user {user_id}")
            player = Player(user_id=user_id)
            db.session.add(player)
        else:
            print(f"Found existing player for user {user_id}")
            
        player.sid = request.sid
        db.session.commit()
        print(f"Player {user_id} connected with session {request.sid}")
        
    except Exception as e:
        print(f"Connection error: {e}")
        import traceback
        traceback.print_exc()
        disconnect()

@socketio.on('create_game')
def create_game():
    try:
        print(f"Create game request from session ID: {request.sid}")
        player = Player.query.filter_by(sid=request.sid).first()
        if not player:
            print("No player found for this session")
            emit('error', {'message': 'Player not found. Please refresh the page.'})
            return

        print(f"Player found: {player.user.email}, current game_id: {player.game_id}")
        
        # Check if the player is already in a game
        if player.game_id:
            emit('error', {'message': 'You are already in a game.'})
            return

        # Generate a unique game code
        attempts = 0
        while attempts < 10:
            game_code = generate_game_code()
            existing_game = Game.query.filter_by(code=game_code).first()
            if not existing_game:
                break
            attempts += 1
        
        if attempts == 10:
            emit('error', {'message': 'Failed to generate unique game code. Please try again.'})
            return

        print(f"Creating game with code: {game_code}")
        game = Game(code=game_code)
        db.session.add(game)
        db.session.commit()

        player.game_id = game.id
        player.is_admin = True
        player.color = generate_random_color()  # Assign random color
        db.session.commit()
        
        print(f"Game created successfully. Player {player.user.email} is now admin of game {game_code}")

        join_room(game_code)
        emit('game_created', {'code': game_code})
        
    except Exception as e:
        print(f"Error creating game: {e}")
        emit('error', {'message': 'Failed to create game. Please try again.'})

@socketio.on('join_game')
def join_game(data):
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return

    # Check if the player is already in a game
    if player.game_id:
        emit('error', {'message': 'You are already in a game.'})
        return

    code = data.get('code')
    game = Game.query.filter_by(code=code).first()
    if game:
        # Check if the room is private (not publicly discoverable)
        if not game.is_public:
            emit('error', {'message': 'This room is private and cannot be joined from the public lobby.'})
            return
        
        # Check if user is banned from this game
        banned = BannedUser.query.filter_by(game_id=game.id, user_id=player.user_id).first()
        if banned:
            emit('error', {'message': 'You are banned from this game.'})
            return
        
        # Check if game is at max capacity
        current_players = Player.query.filter_by(game_id=game.id).count()
        if current_players >= game.max_players:
            emit('error', {'message': f'Game is full ({game.max_players}/{game.max_players} players).'})
            return
        
        player.game_id = game.id
        player.is_admin = False
        player.color = generate_random_color()  # Assign random color
        db.session.commit()

        join_room(code)
        # Notify all players in the room that someone joined
        emit('player_joined', {
            'name': get_username_from_email(player.user.email),
            'full_email': player.user.email,
            'is_admin': player.is_admin,
            'is_alive': player.is_alive,
            'color': player.color
        }, room=code)
        emit('join_success', {'code': code})
        print(f"Player {player.user.email} joined game {code}")
    else:
        emit('error', {'message': 'Game not found'})

@socketio.on('join_room')
def on_join_room(data):
    """Handle player joining a game room when entering game page"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    if not code:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only join if player is part of this game
    if player.game_id == game.id:
        join_room(code)
        print(f"Player {player.user.email} joined room {code}")
        
        # Send current player list to the newly joined player
        players_in_game = Player.query.filter_by(game_id=game.id).all()
        player_list = [{
            'name': get_username_from_email(p.user.email),
            'full_email': p.user.email,
            'is_admin': p.is_admin,
            'is_alive': p.is_alive,
            'color': p.color
        } for p in players_in_game if p.user]
        
        # Send chat history to newly joined player
        chat_messages = ChatMessage.query.filter_by(game_id=game.id).order_by(ChatMessage.timestamp.asc()).limit(50).all()
        chat_history = []
        for msg in chat_messages:
            # Find the player who sent this message to get their color
            sender_player = Player.query.filter_by(user_id=msg.user_id, game_id=game.id).first()
            chat_history.append({
                'name': get_username_from_email(msg.user.email),
                'message': msg.message,
                'timestamp': int(msg.timestamp.timestamp() * 1000),
                'color': sender_player.color if sender_player else '#000000'
            })
        
        # Prepare comprehensive game status
        game_status_data = {
            'players': player_list,
            'current_user': {
                'name': player.user.email,
                'is_admin': player.is_admin,
                'role': player.role,
                'is_alive': player.is_alive
            },
            'chat_history': chat_history,
            'game_state': game.state,
            'current_phase': game.current_phase,
            'day_number': game.day_number,
            'game_settings': {
                'min_players': game.min_players,
                'max_players': game.max_players,
                'round_time': game.round_time,
                'break_time': game.break_time,
                'is_public': game.is_public
            }
        }
        
        # Add phase end time if game is active
        if game.phase_end_time:
            game_status_data['phase_end_time'] = int(game.phase_end_time.timestamp() * 1000)
            
        # Add vote counts for active game phases
        if game.current_phase == 'day':
            game_status_data['vote_counts'] = get_vote_counts(game.id, 'day')
        elif game.current_phase == 'night' and player.role == 'mafia':
            game_status_data['vote_counts'] = get_vote_counts(game.id, 'night')
            
        # Add investigation results for sheriff
        if player.role == 'sheriff':
            investigations = Investigation.query.filter_by(
                game_id=game.id, 
                sheriff_id=player.id
            ).all()
            game_status_data['investigations'] = [{
                'target': inv.target.user.email,
                'result': inv.result,
                'night': inv.night_number
            } for inv in investigations]
        
        emit('current_players', game_status_data)
        
        # Notify others that this player is now in the room
        emit('player_entered_room', {
            'name': player.user.email,
            'is_admin': player.is_admin
        }, room=code, include_self=False)
    else:
        emit('error', {'message': 'You are not part of this game.'})

@socketio.on('send_message')
def handle_message(data):
    """Handle chat messages within a game room"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    message = data.get('message')
    
    if not code or not message:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow messages if player is part of this game
    if player.game_id == game.id:
        # Save message to database
        chat_message = ChatMessage(
            game_id=game.id,
            user_id=player.user_id,
            message=message
        )
        db.session.add(chat_message)
        db.session.commit()
        
        print(f"Chat message in {code} from {player.user.email}: {message}")
        
        # Emit to all players in the room with color and username
        emit('new_message', {
            'name': get_username_from_email(player.user.email),
            'message': message,
            'timestamp': int(chat_message.timestamp.timestamp() * 1000),  # Milliseconds
            'color': player.color
        }, room=code)
    else:
        emit('error', {'message': 'You are not part of this game.'})

@socketio.on('update_settings')
def update_settings(data):
    """Handle game settings updates by admin"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    min_players = data.get('min_players')
    max_players = data.get('max_players')
    round_time = data.get('round_time')
    break_time = data.get('break_time')
    is_public = data.get('is_public')
    
    if not code:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow admin to update settings
    if player.game_id == game.id and player.is_admin:
        try:
            if min_players:
                game.min_players = int(min_players)
            if max_players:
                game.max_players = int(max_players)
            if round_time:
                game.round_time = int(round_time)
            if break_time:
                game.break_time = int(break_time)
            if is_public is not None:
                game.is_public = bool(is_public)
            
            db.session.commit()
            print(f"Settings updated for game {code} by {player.user.email}")
            
            # Notify all players in the room about settings update
            emit('settings_updated', {
                'min_players': game.min_players,
                'max_players': game.max_players,
                'round_time': game.round_time,
                'break_time': game.break_time,
                'is_public': game.is_public
            }, room=code)
            
        except ValueError:
            emit('error', {'message': 'Invalid settings values'})
    else:
        emit('error', {'message': 'Only game admin can update settings.'})

@socketio.on('start_game')
def start_game(data):
    """Handle game start by admin"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    if not code:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow admin to start game
    if player.game_id == game.id and player.is_admin:
        # Check minimum players
        players_count = Player.query.filter_by(game_id=game.id).count()
        if players_count < game.min_players:
            emit('error', {'message': f'Need at least {game.min_players} players to start. Currently have {players_count}.'})
            return
            
        # Clear any old votes before starting
        Vote.query.filter_by(game_id=game.id).delete()
        db.session.commit()

        # Update game state and start first day phase
        game.state = 'playing'
        game.current_phase = 'day'
        game.day_number = 1
        import datetime
        game.phase_end_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=game.round_time)
        
        # Assign roles to players
        players_in_game = Player.query.filter_by(game_id=game.id).all()
        roles = assign_roles(players_in_game)
        
        for p, role in zip(players_in_game, roles):
            p.role = role
            p.votes = 0  # Reset votes
            
        db.session.commit()
        
        print(f"Game {code} started by {player.user.email}")
        
        # Notify all players that game has started
        players_in_game = Player.query.filter_by(game_id=game.id).all()
        
        # Send personalized game_started event to each player
        for p in players_in_game:
            emit('game_started', {
                'message': f'Game has started! You are a {p.role.upper()}.',
                'phase': 'Day',
                'day_number': game.day_number,
                'your_role': p.role,
                'current_user_email': p.user.email,
                'phase_end_time': int(game.phase_end_time.timestamp() * 1000),
                'alive_players': [{
                    'name': player.user.email,
                    'is_alive': player.is_alive
                } for player in players_in_game]
            }, room=p.sid)
        
        # Start phase timer
        start_phase_timer(game.id, code)
        
    else:
        emit('error', {'message': 'Only game admin can start the game.'})

@socketio.on('restart_game')
def restart_game(data):
    """Handle game restart by admin"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    if not code:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow admin to restart game
    if player.game_id == game.id and player.is_admin:
        print(f"RESTART: Game {code} restart initiated by {player.user.email}")
        
        # FIRST: Set restart flag and immediately clear phase_end_time to stop any running timers
        old_phase_end_time = game.phase_end_time
        game.restart_flag = True  # Signal all timer threads to stop
        game.phase_end_time = None
        game.state = 'lobby'  # Change state immediately for timer detection
        db.session.commit()  # Commit immediately to stop timers
        print(f"RESTART: Timer stopped - phase_end_time cleared from {old_phase_end_time} to None, restart flag set")
        
        # SECOND: Send immediate timer reset to clients
        socketio.emit('timer_reset', {
            'message': 'Game restarted - timer stopped immediately'
        }, room=code)
        print(f"RESTART: Timer reset event sent to all clients")
        
        # Give a brief moment for timer threads to detect the change
        import time
        time.sleep(0.2)  # Slightly longer to ensure detection
        
        # THIRD: Reset all remaining game state
        game.current_phase = 'lobby'
        game.day_number = 1
        game.winner = None
        game.last_eliminated_role = None  # Clear elimination tracking
        game.restart_flag = False  # Clear the restart flag
        
        # Reset all players in this game
        players_in_game = Player.query.filter_by(game_id=game.id).all()
        for p in players_in_game:
            p.role = 'unassigned'
            p.is_alive = True
            p.votes = 0
            
        # Delete votes and investigations from previous game
        Vote.query.filter_by(game_id=game.id).delete()
        Investigation.query.filter_by(game_id=game.id).delete()
        
        db.session.commit()
        print(f"RESTART: Game state reset complete")
        
        # FOURTH: Notify all players that game has been restarted
        emit('game_restarted', {
            'message': 'Game has been restarted by admin. Ready to play again!',
        }, room=code)
        
        # Send updated player list individually to each client with correct user status
        players_in_game = Player.query.filter_by(game_id=game.id).all()
        player_list = [{
            'name': p.user.email,
            'is_admin': p.is_admin,
            'is_alive': p.is_alive
        } for p in players_in_game if p.user]
        
        # Send personalized data to each player
        for p in players_in_game:
            if p.user and p.sid:
                socketio.emit('current_players', {
                    'players': player_list,
                    'current_user': {
                        'name': p.user.email,
                        'is_admin': p.is_admin
                    },
                    'chat_history': [],  # Clear chat for fresh start
                    'game_state': game.state
                }, room=p.sid)
        
        print(f"RESTART: Game {code} restart complete")
        
    else:
        emit('error', {'message': 'Only game admin can restart the game.'})

@socketio.on('close_room')
def close_room(data):
    """Handle room closing by admin"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    if not code:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow admin to close room
    if player.game_id == game.id and player.is_admin:
        # Notify all players that room is closing
        emit('room_closing', {
            'message': 'Room is being closed by admin. You will be redirected to lobby.',
            'redirect_delay': 3000  # 3 seconds
        }, room=code)
        
        # Remove all players from this game
        players_in_game = Player.query.filter_by(game_id=game.id).all()
        for p in players_in_game:
            p.game_id = None
            p.is_admin = False
            p.role = 'unassigned'
            p.is_alive = True
            p.votes = 0
            leave_room(code, sid=p.sid)
            
        # Delete votes
        Vote.query.filter_by(game_id=game.id).delete()
        
        # Delete investigations
        Investigation.query.filter_by(game_id=game.id).delete()
        
        # Delete chat messages
        ChatMessage.query.filter_by(game_id=game.id).delete()
        
        # Delete the game
        db.session.delete(game)
        db.session.commit()
        
        print(f"Room {code} closed by {player.user.email}")
        
    else:
        emit('error', {'message': 'Only game admin can close the room.'})

@socketio.on('get_user_info')
def get_user_info():
    """Get user information and current game status"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player or not player.user:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    user_info = {
        'email': player.user.email,
        'current_game': None
    }
    
    if player.game_id:
        game = Game.query.filter_by(id=player.game_id).first()
        if game:
            user_info['current_game'] = {
                'code': game.code,
                'state': game.state
            }
    
    emit('user_info', user_info)

@socketio.on('cast_vote')
def cast_vote(data):
    """Handle player voting"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    target_email = data.get('target')
    
    if not code or not target_email:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game or game.current_phase not in ['day', 'night']:
        emit('error', {'message': 'Voting is not allowed in current phase.'})
        return
    
    # Check if player is alive and part of this game
    if player.game_id != game.id or not player.is_alive:
        emit('error', {'message': 'You cannot vote.'})
        return
    
    # Prevent players from voting for themselves
    if target_email == player.user.email:
        emit('error', {'message': 'You cannot vote for yourself.'})
        return
        
    # Find target player
    target_user = User.query.filter_by(email=target_email).first()
    if not target_user:
        emit('error', {'message': 'Target player not found.'})
        return
        
    target_player = Player.query.filter_by(user_id=target_user.id, game_id=game.id).first()
    if not target_player or not target_player.is_alive:
        emit('error', {'message': 'Cannot vote for this player.'})
        return
    
    # Check role restrictions for night phase
    if game.current_phase == 'night':
        # NEW CONDITIONAL LOGIC: Night actions based on who was eliminated during day
        if player.role == 'mafia':
            # Mafia can only vote if a mafia member was eliminated during the day
            if game.last_eliminated_role != 'mafia':
                emit('error', {'message': 'Mafia can only vote if a mafia member was eliminated during the day.'})
                return
        else:
            emit('error', {'message': 'Only mafia can vote during night phase.'})
            return
        
    # Remove any existing vote from this player for this phase
    existing_votes = Vote.query.filter_by(
        game_id=game.id, 
        voter_id=player.id, 
        phase=game.current_phase
    ).all()
    for vote in existing_votes:
        db.session.delete(vote)
    
    # Cast new vote
    new_vote = Vote(
        game_id=game.id,
        voter_id=player.id,
        target_id=target_player.id,
        phase=game.current_phase
    )
    db.session.add(new_vote)
    db.session.commit()
    
    print(f"Player {player.user.email} voted for {target_player.user.email} in {game.current_phase} phase")
    
    # Get current vote count
    vote_counts = get_vote_counts(game.id, game.current_phase)
    
    # Emit vote update to room (but hide night votes from non-mafia)
    if game.current_phase == 'day':
        emit('vote_cast', {
            'voter': player.user.email,
            'target': target_player.user.email,
            'vote_counts': vote_counts
        }, room=code)
    else:  # night phase - only send to mafia
        mafia_players = Player.query.filter_by(game_id=game.id, role='mafia', is_alive=True).all()
        for mafia in mafia_players:
            emit('vote_cast', {
                'voter': player.user.email,
                'target': target_player.user.email,
                'vote_counts': vote_counts
            }, room=mafia.sid)

@socketio.on('investigate')
def investigate(data):
    """Handle Sheriff investigation"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    target_email = data.get('target')
    
    if not code or not target_email:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game or game.current_phase != 'night':
        emit('error', {'message': 'Investigation is only allowed during night phase.'})
        return
    
    # Check if player is sheriff, alive and part of this game
    if player.game_id != game.id or not player.is_alive or player.role != 'sheriff':
        emit('error', {'message': 'Only the sheriff can investigate.'})
        return
        
    # NEW CONDITIONAL LOGIC: Sheriff can only investigate if a citizen or sheriff was eliminated during the day
    if game.last_eliminated_role not in ['citizen', 'sheriff']:
        emit('error', {'message': 'Sheriff can only investigate if a citizen or sheriff was eliminated during the day.'})
        return
        
    # Check if sheriff already investigated this night
    existing_investigation = Investigation.query.filter_by(
        game_id=game.id, 
        sheriff_id=player.id, 
        night_number=game.day_number
    ).first()
    if existing_investigation:
        emit('error', {'message': 'You have already investigated someone this night.'})
        return
        
    # Find target player
    target_user = User.query.filter_by(email=target_email).first()
    if not target_user:
        emit('error', {'message': 'Target player not found.'})
        return
        
    target_player = Player.query.filter_by(user_id=target_user.id, game_id=game.id).first()
    if not target_player or not target_player.is_alive:
        emit('error', {'message': 'Cannot investigate this player.'})
        return
    
    # Determine investigation result
    result = 'suspicious' if target_player.role == 'mafia' else 'innocent'
    
    # Save investigation
    investigation = Investigation(
        game_id=game.id,
        sheriff_id=player.id,
        target_id=target_player.id,
        result=result,
        night_number=game.day_number
    )
    db.session.add(investigation)
    db.session.commit()
    
    print(f"Sheriff {player.user.email} investigated {target_player.user.email} and found them {result}")
    
    # Send result to sheriff
    emit('investigation_result', {
        'target': target_player.user.email,
        'result': result,
        'message': f'Investigation complete: {target_player.user.email} appears {result}.'
    })

@socketio.on('kick_player')
def kick_player(data):
    """Handle kicking a player from the game by admin"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    target_email = data.get('target_email')
    
    if not code or not target_email:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow admin to kick players
    if player.game_id == game.id and player.is_admin:
        # Find target player
        target_user = User.query.filter_by(email=target_email).first()
        if not target_user:
            emit('error', {'message': 'Target player not found.'})
            return
            
        target_player = Player.query.filter_by(user_id=target_user.id, game_id=game.id).first()
        if not target_player:
            emit('error', {'message': 'Target player is not in this game.'})
            return
        
        # Prevent admin from kicking themselves
        if target_player.id == player.id:
            emit('error', {'message': 'You cannot kick yourself.'})
            return
        
        # Remove player from game
        target_player.game_id = None
        target_player.is_admin = False
        target_player.role = 'unassigned'
        target_player.is_alive = True
        target_player.votes = 0
        
        # Remove their votes
        Vote.query.filter_by(voter_id=target_player.id, game_id=game.id).delete()
        Vote.query.filter_by(target_id=target_player.id, game_id=game.id).delete()
        
        # Remove their investigations
        Investigation.query.filter_by(sheriff_id=target_player.id, game_id=game.id).delete()
        Investigation.query.filter_by(target_id=target_player.id, game_id=game.id).delete()
        
        db.session.commit()
        
        # Notify the kicked player
        emit('player_kicked', {
            'message': 'You have been kicked from the game by the admin.',
            'redirect_delay': 3000
        }, room=target_player.sid)
        
        # Make them leave the room
        leave_room(code, sid=target_player.sid)
        
        # Notify other players
        emit('player_removed', {
            'player': target_email,
            'action': 'kicked',
            'message': f'{target_email} was kicked from the game.'
        }, room=code)
        
        print(f"Player {target_email} was kicked from game {code} by {player.user.email}")
        
    else:
        emit('error', {'message': 'Only game admin can kick players.'})

@socketio.on('ban_player')
def ban_player(data):
    """Handle banning a player from the game by admin"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    target_email = data.get('target_email')
    
    if not code or not target_email:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow admin to ban players
    if player.game_id == game.id and player.is_admin:
        # Find target player
        target_user = User.query.filter_by(email=target_email).first()
        if not target_user:
            emit('error', {'message': 'Target player not found.'})
            return
            
        target_player = Player.query.filter_by(user_id=target_user.id, game_id=game.id).first()
        if not target_player:
            emit('error', {'message': 'Target player is not in this game.'})
            return
        
        # Prevent admin from banning themselves
        if target_player.id == player.id:
            emit('error', {'message': 'You cannot ban yourself.'})
            return
        
        # Check if already banned
        existing_ban = BannedUser.query.filter_by(game_id=game.id, user_id=target_user.id).first()
        if existing_ban:
            emit('error', {'message': 'Player is already banned from this game.'})
            return
        
        # Add to banned list
        banned_user = BannedUser(
            game_id=game.id,
            user_id=target_user.id,
            banned_by_id=player.user_id
        )
        db.session.add(banned_user)
        
        # Remove player from game
        target_player.game_id = None
        target_player.is_admin = False
        target_player.role = 'unassigned'
        target_player.is_alive = True
        target_player.votes = 0
        
        # Remove their votes
        Vote.query.filter_by(voter_id=target_player.id, game_id=game.id).delete()
        Vote.query.filter_by(target_id=target_player.id, game_id=game.id).delete()
        
        # Remove their investigations
        Investigation.query.filter_by(sheriff_id=target_player.id, game_id=game.id).delete()
        Investigation.query.filter_by(target_id=target_player.id, game_id=game.id).delete()
        
        db.session.commit()
        
        # Notify the banned player
        emit('player_banned', {
            'message': 'You have been banned from this game by the admin. You cannot rejoin.',
            'redirect_delay': 3000
        }, room=target_player.sid)
        
        # Make them leave the room
        leave_room(code, sid=target_player.sid)
        
        # Notify other players
        emit('player_removed', {
            'player': target_email,
            'action': 'banned',
            'message': f'{target_email} was banned from the game.'
        }, room=code)
        
        print(f"Player {target_email} was banned from game {code} by {player.user.email}")
        
    else:
        emit('error', {'message': 'Only game admin can ban players.'})

@socketio.on('leave_game')
def leave_game(data):
    """Handle player leaving a game"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        emit('error', {'message': 'Player not found. Please refresh the page.'})
        return
    
    code = data.get('code')
    if not code:
        return
        
    game = Game.query.filter_by(code=code).first()
    if not game:
        emit('error', {'message': 'Game not found'})
        return
    
    # Only allow players to leave their own game
    if player.game_id == game.id:
        # Remove player from game
        player.game_id = None
        player.is_admin = False  # Remove admin status if they had it
        player.role = 'unassigned'
        player.is_alive = True
        player.votes = 0
        
        # Remove their votes
        Vote.query.filter_by(voter_id=player.id, game_id=game.id).delete()
        Vote.query.filter_by(target_id=player.id, game_id=game.id).delete()
        
        # Remove their investigations
        Investigation.query.filter_by(sheriff_id=player.id, game_id=game.id).delete()
        Investigation.query.filter_by(target_id=player.id, game_id=game.id).delete()
        
        db.session.commit()
        
        # Make them leave the room
        leave_room(code)
        
        # Get updated player list after removal
        remaining_players = Player.query.filter_by(game_id=game.id).all()
        updated_player_list = [{
            'name': p.user.email,
            'is_admin': p.is_admin,
            'is_alive': p.is_alive,
            'role': p.role if game.state != 'lobby' else 'unassigned'
        } for p in remaining_players if p.user]
        
        # Notify other players that this player left and send updated player list
        emit('player_left', {
            'player': player.user.email,
            'message': f'{player.user.email} has left the game.',
            'updated_players': updated_player_list
        }, room=code)
        
        # Send confirmation to the leaving player
        emit('leave_success', {
            'message': 'You have successfully left the game.'
        })
        
        print(f"Player {player.user.email} left game {code}")
        
        # Check if there are any admin players left, if not, make someone else admin
        remaining_players = Player.query.filter_by(game_id=game.id).all()
        if remaining_players:
            admin_exists = any(p.is_admin for p in remaining_players)
            if not admin_exists:
                # Make the first remaining player admin
                first_player = remaining_players[0]
                first_player.is_admin = True
                db.session.commit()
                
                # Notify the new admin
                emit('admin_promoted', {
                    'message': 'You are now the game admin since the previous admin left.'
                }, room=first_player.sid)
                
                # Notify other players about the new admin
                emit('new_admin', {
                    'admin': first_player.user.email,
                    'message': f'{first_player.user.email} is now the game admin.'
                }, room=code)
        else:
            # No players left, delete the game
            # Delete votes
            Vote.query.filter_by(game_id=game.id).delete()
            
            # Delete investigations
            Investigation.query.filter_by(game_id=game.id).delete()
            
            # Delete chat messages
            ChatMessage.query.filter_by(game_id=game.id).delete()
            
            # Delete the game
            db.session.delete(game)
            db.session.commit()
            
            print(f"Game {code} deleted - no players remaining")
    else:
        emit('error', {'message': 'You are not part of this game.'})

@socketio.on('get_game_status')
def get_game_status(data):
    """Send current game status to player"""
    player = Player.query.filter_by(sid=request.sid).first()
    if not player:
        return
    
    code = data.get('code')
    game = Game.query.filter_by(code=code).first()
    if not game or player.game_id != game.id:
        return
        
    # Get all alive players
    alive_players = Player.query.filter_by(game_id=game.id, is_alive=True).all()
    
    status = {
        'phase': game.current_phase,
        'day_number': game.day_number,
        'your_role': player.role,
        'is_alive': player.is_alive,
        'alive_players': [{
            'name': p.user.email,
            'is_alive': p.is_alive
        } for p in alive_players],
        'phase_end_time': int(game.phase_end_time.timestamp() * 1000) if game.phase_end_time else None
    }
    
    # Add vote counts if appropriate
    if game.current_phase == 'day':
        status['vote_counts'] = get_vote_counts(game.id, 'day')
    elif game.current_phase == 'night' and player.role == 'mafia':
        status['vote_counts'] = get_vote_counts(game.id, 'night')
    
    # Add investigation results for sheriff
    if player.role == 'sheriff':
        investigations = Investigation.query.filter_by(
            game_id=game.id, 
            sheriff_id=player.id
        ).all()
        status['investigations'] = [{
            'target': inv.target.user.email,
            'result': inv.result,
            'night': inv.night_number
        } for inv in investigations]
    
    emit('game_status', status)

def get_vote_counts(game_id, phase):
    """Get vote counts for a specific game and phase"""
    votes = Vote.query.filter_by(game_id=game_id, phase=phase).all()
    vote_counts = {}
    
    for vote in votes:
        target_name = vote.target.user.email
        if target_name not in vote_counts:
            vote_counts[target_name] = 0
        vote_counts[target_name] += 1
    
    return vote_counts

def start_phase_timer(game_id, room_code):
    """Start a timer for the current phase"""
    import threading
    import time
    
    def phase_timer():
        with app.app_context():
            game = Game.query.filter_by(id=game_id).first()
            if not game:
                print(f"TIMER: Timer aborted for game {game_id}: game no longer exists")
                return
            
            # Capture the initial phase and phase_end_time when timer starts
            initial_phase = game.current_phase
            initial_phase_end_time = game.phase_end_time
            initial_state = game.state
            initial_day_number = game.day_number
            
            # Use different time based on current phase
            if game.current_phase == 'break':
                phase_time = game.break_time
            else:
                phase_time = game.round_time
            
            print(f"TIMER: Starting timer for game {game_id} in phase {initial_phase} for {phase_time} seconds (state: {initial_state}, day: {initial_day_number})")
            
            # Send timer updates every second with immediate stop detection
            for remaining in range(phase_time, 0, -1):
                # First check stop conditions before doing anything else
                # Force refresh database session to get latest state
                db.session.expire_all()
                current_game = Game.query.filter_by(id=game_id).first()
                if not current_game:
                    print(f"TIMER: Timer stopped for game {game_id}: game no longer exists")
                    return
                
                # PRIMARY CHECK: Restart flag is set - stop immediately
                if current_game.restart_flag:
                    print(f"TIMER: Timer stopped for game {game_id}: restart flag is set")
                    return
                
                # SECONDARY CHECK: Game was restarted if state changed to lobby
                if current_game.state == 'lobby':
                    print(f"TIMER: Timer stopped for game {game_id}: game state is now lobby (restarted)")
                    return
                
                # TERTIARY CHECK: Game is no longer playing
                if current_game.state != 'playing':
                    print(f"TIMER: Timer stopped for game {game_id}: game state changed to {current_game.state}")
                    return
                
                # QUATERNARY CHECK: Day number reset indicates restart
                if current_game.day_number < initial_day_number:
                    print(f"TIMER: Timer stopped for game {game_id}: day number reset from {initial_day_number} to {current_game.day_number} (restart detected)")
                    return
                
                # QUINARY CHECK: Phase or phase_end_time changed externally
                if (current_game.current_phase != initial_phase or 
                    (current_game.phase_end_time != initial_phase_end_time)):
                    print(f"TIMER: Timer stopped for game {game_id}: phase or timing changed externally")
                    return
                
                # All checks passed, send timer update
                socketio.emit('timer_update', {
                    'time_remaining': remaining,
                    'total_time': phase_time
                }, room=room_code)
                print(f"TIMER: Game {game_id} - {remaining} seconds remaining in {initial_phase}")
                
                # Sleep with frequent wake-ups to check stop conditions
                for sleep_count in range(10):  # Check 10 times during 1 second
                    time.sleep(0.1)  # Sleep for 0.1 seconds each time
                    
                    # Check stop conditions during sleep
                    current_game = Game.query.filter_by(id=game_id).first()
                    if not current_game:
                        print(f"TIMER: Timer stopped for game {game_id}: game no longer exists (during sleep)")
                        return
                    
                    if current_game.restart_flag:
                        print(f"TIMER: Timer stopped for game {game_id}: restart flag is set (during sleep)")
                        return
                    
                    if current_game.state == 'lobby':
                        print(f"TIMER: Timer stopped for game {game_id}: game state is now lobby (during sleep)")
                        return
                    
                    if current_game.state != 'playing':
                        print(f"TIMER: Timer stopped for game {game_id}: game state changed to {current_game.state} (during sleep)")
                        return
                    
                    if current_game.day_number < initial_day_number:
                        print(f"TIMER: Timer stopped for game {game_id}: day number reset (during sleep)")
                        return
                    
                    if (current_game.current_phase != initial_phase or 
                        (current_game.phase_end_time != initial_phase_end_time)):
                        print(f"TIMER: Timer stopped for game {game_id}: phase or timing changed externally (during sleep)")
                        return
            
            # Time's up - but triple check that game is still in the exact same state before advancing
            final_game = Game.query.filter_by(id=game_id).first()
            if (final_game and 
                final_game.state == 'playing' and  # Must still be playing
                final_game.current_phase == initial_phase and  # Same phase
                final_game.day_number == initial_day_number):  # Same day (no restart)
                print(f"TIMER: Timer completed for game {game_id}, advancing phase from {initial_phase}")
                advance_phase(final_game, room_code)
            else:
                print(f"TIMER: Timer completed for game {game_id} but game state changed during countdown - NOT advancing phase")
                if final_game:
                    print(f"  Final state: {final_game.state} (was {initial_state})")
                    print(f"  Final phase: {final_game.current_phase} (was {initial_phase})")
                    print(f"  Final day: {final_game.day_number} (was {initial_day_number})")
                else:
                    print(f"  Game no longer exists")
    
    timer_thread = threading.Thread(target=phase_timer, name=f"Timer-Game-{game_id}-{room_code}")
    timer_thread.daemon = True
    timer_thread.start()
    print(f"TIMER: Timer thread started for game {game_id}")

def advance_phase(game, room_code):
    """Advance game to next phase"""
    print(f"Advancing phase for game {room_code} from {game.current_phase}")
    
    if game.current_phase == 'day':
        # Process day votes - eliminate player with most votes
        vote_counts = get_vote_counts(game.id, 'day')
        eliminated_email = None
        eliminated_role = None
        if vote_counts:
            # Find player with most votes
            eliminated_email = max(vote_counts.keys(), key=lambda x: vote_counts[x])
            eliminated_user = User.query.filter_by(email=eliminated_email).first()
            eliminated_player = Player.query.filter_by(user_id=eliminated_user.id, game_id=game.id).first()
            
            eliminated_role = eliminated_player.role
            eliminated_player.is_alive = False
            
            # Store the eliminated player's role for conditional night actions
            game.last_eliminated_role = eliminated_role
            
            socketio.emit('player_eliminated', {
                'player': eliminated_email,
                'phase': 'Day',
                'vote_counts': vote_counts
            }, room=room_code)
        
        # Clear day votes after processing
        Vote.query.filter_by(game_id=game.id, phase='day').delete()
        db.session.commit()
        
        # Check win conditions
        if check_win_condition(game):
            return
        
        # Start break phase before night
        game.current_phase = 'break'
        game.next_phase = 'night'  # Set next phase explicitly
        import datetime
        game.phase_end_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=game.break_time)
        db.session.commit()
        
        break_message = f"Day {game.day_number} has ended."
        if eliminated_email:
            break_message += f" {eliminated_email} was eliminated."
        
        # Add conditional night actions information based on who was eliminated
        if eliminated_role == 'mafia':
            break_message += f" Since a mafia member was eliminated, mafia can kill tonight."
        elif eliminated_role in ['citizen', 'sheriff']:
            break_message += f" Since a citizen was eliminated, sheriff can investigate tonight."
        else:
            break_message += f" Night actions depend on who was eliminated during the day."
            
        break_message += f" Night phase will begin in {game.break_time} seconds."
        
        socketio.emit('phase_change', {
            'phase': 'Break',
            'day_number': game.day_number,
            'message': break_message,
            'phase_end_time': int(game.phase_end_time.timestamp() * 1000),
            'next_phase': 'Night'
        }, room=room_code)
        
        start_phase_timer(game.id, room_code)
        
    elif game.current_phase == 'night':
        # Process night votes - mafia eliminates someone
        vote_counts = get_vote_counts(game.id, 'night')
        eliminated_email = None
        if vote_counts:
            eliminated_email = max(vote_counts.keys(), key=lambda x: vote_counts[x])
            eliminated_user = User.query.filter_by(email=eliminated_email).first()
            eliminated_player = Player.query.filter_by(user_id=eliminated_user.id, game_id=game.id).first()
            
            eliminated_player.is_alive = False
            
            socketio.emit('player_eliminated', {
                'player': eliminated_email,
                'phase': 'Night',
                'message': f'{eliminated_email} was eliminated by the mafia.'
            }, room=room_code)
        
        # Clear night votes after processing
        Vote.query.filter_by(game_id=game.id, phase='night').delete()
        db.session.commit()
        
        # Check win conditions
        if check_win_condition(game):
            return
        
        # Move to next day
        game.day_number += 1
        
        # Start break phase before day
        game.current_phase = 'break'
        game.next_phase = 'day'  # Set next phase explicitly
        import datetime
        game.phase_end_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=game.break_time)
        db.session.commit()
        
        break_message = f"Night has ended."
        if eliminated_email:
            break_message += f" {eliminated_email} was eliminated during the night."
        break_message += f" Day {game.day_number} will begin in {game.break_time} seconds."
        
        socketio.emit('phase_change', {
            'phase': 'Break',
            'day_number': game.day_number,
            'message': break_message,
            'phase_end_time': int(game.phase_end_time.timestamp() * 1000),
            'next_phase': 'Day'
        }, room=room_code)
        
        start_phase_timer(game.id, room_code)
        
    elif game.current_phase == 'break':
        # Use the next_phase field that was set when entering break phase
        # This is much more reliable than checking votes (which get deleted)
        
        if game.next_phase == 'day':
            # Go to day phase
            game.current_phase = 'day'
            game.next_phase = None  # Clear next phase
            import datetime
            game.phase_end_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=game.round_time)
            
            socketio.emit('phase_change', {
                'phase': 'Day',
                'day_number': game.day_number,
                'message': f'Day {game.day_number} begins. Discuss and vote to eliminate a suspected mafia member.',
                'phase_end_time': int(game.phase_end_time.timestamp() * 1000)
            }, room=room_code)
            
        elif game.next_phase == 'night':
            # Go to night phase
            game.current_phase = 'night'
            game.next_phase = None  # Clear next phase
            import datetime
            game.phase_end_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=game.round_time)
            
            socketio.emit('phase_change', {
                'phase': 'Night',
                'day_number': game.day_number,
                'message': 'Night falls. Mafia, choose your target.',
                'phase_end_time': int(game.phase_end_time.timestamp() * 1000)
            }, room=room_code)
            
        else:
            # Fallback: shouldn't happen, but default to day if next_phase is missing
            print(f"WARNING: Break phase without next_phase set, defaulting to day for game {game.id}")
            game.current_phase = 'day'
            game.next_phase = None
            import datetime
            game.phase_end_time = datetime.datetime.utcnow() + datetime.timedelta(seconds=game.round_time)
            
            socketio.emit('phase_change', {
                'phase': 'Day',
                'day_number': game.day_number,
                'message': f'Day {game.day_number} begins. Discuss and vote to eliminate a suspected mafia member.',
                'phase_end_time': int(game.phase_end_time.timestamp() * 1000)
            }, room=room_code)
        
        db.session.commit()
        start_phase_timer(game.id, room_code)

def check_win_condition(game):
    """Check if game has ended and determine winner"""
    alive_players = Player.query.filter_by(game_id=game.id, is_alive=True).all()
    alive_mafia = [p for p in alive_players if p.role == 'mafia']
    alive_citizens = [p for p in alive_players if p.role in ['citizen', 'sheriff']]
    
    print(f"Win condition check: {len(alive_mafia)} mafia vs {len(alive_citizens)} citizens alive")
    
    winner = None
    message = None
    
    if len(alive_mafia) == 0:
        winner = 'citizens'
        message = 'Citizens win! All mafia members have been eliminated.'
    elif len(alive_mafia) >= len(alive_citizens):
        winner = 'mafia'
        message = 'Mafia wins! They now equal or outnumber the citizens.'
    
    if winner:
        game.state = 'finished'
        game.winner = winner
        db.session.commit()
        
        # Get room code
        room_code = game.code
        
        # Send personalized win/loss messages to each player
        all_players = Player.query.filter_by(game_id=game.id).all()
        for player in all_players:
            player_won = False
            if winner == 'citizens' and player.role in ['citizen', 'sheriff']:
                player_won = True
            elif winner == 'mafia' and player.role == 'mafia':
                player_won = True
            
            personal_message = f"🎉 You WON! {message}" if player_won else f"💀 You LOST! {message}"
            
            socketio.emit('game_ended', {
                'winner': winner,
                'message': message,
                'personal_result': 'win' if player_won else 'loss',
                'personal_message': personal_message,
                'final_roles': {p.user.email: p.role for p in all_players}
            }, room=player.sid)
        
        # Auto-restart the game after 3 seconds
        import threading
        def auto_restart():
            import time
            time.sleep(3)
            with app.app_context():
                # Re-fetch the game to make sure it still exists
                current_game = Game.query.filter_by(id=game.id).first()
                if current_game and current_game.state == 'finished':
                    auto_restart_game(current_game)
        
        restart_thread = threading.Thread(target=auto_restart)
        restart_thread.daemon = True
        restart_thread.start()
        
        return True
    
    return False

def auto_restart_game(game):
    """Automatically restart game after it ends"""
    print(f"Auto-restarting game {game.code}")
    
    # Reset game state and clear timer
    game.state = 'lobby'
    game.current_phase = 'lobby'
    game.phase_end_time = None  # This will stop any running timer
    game.day_number = 1
    game.winner = None
    game.last_eliminated_role = None  # Clear elimination tracking
    
    # Reset all players in this game
    players_in_game = Player.query.filter_by(game_id=game.id).all()
    for p in players_in_game:
        p.role = 'unassigned'
        p.is_alive = True
        p.votes = 0
        
    # Delete votes and investigations from previous game
    Vote.query.filter_by(game_id=game.id).delete()
    Investigation.query.filter_by(game_id=game.id).delete()
    
    db.session.commit()
    
    # Notify all players that game has been auto-restarted
    socketio.emit('game_restarted', {
        'message': 'Game has been automatically restarted. Ready to play again!',
    }, room=game.code)
    
    # Send personalized current_players data to each player individually
    player_list = [{
        'name': p.user.email,
        'is_admin': p.is_admin,
        'is_alive': p.is_alive
    } for p in players_in_game if p.user]
    
    # Send personalized data to each player
    for p in players_in_game:
        if p.user and p.sid:
            socketio.emit('current_players', {
                'players': player_list,
                'current_user': {
                    'name': p.user.email,
                    'is_admin': p.is_admin,
                    'role': p.role,
                    'is_alive': p.is_alive
                },
                'chat_history': [],  # Clear chat for fresh start
                'game_state': game.state,
                'current_phase': game.current_phase,
                'day_number': game.day_number
            }, room=p.sid)

def assign_roles(players):
    """Assign mafia roles to players"""
    num_players = len(players)
    num_mafia = max(1, num_players // 3)  # 1 mafia per 3 players
    
    roles = []
    
    # Add mafia
    roles.extend(['mafia'] * num_mafia)
    
    # Add sheriff if enough players (5+)
    if num_players >= 5:
        roles.append('sheriff')
        roles.extend(['citizen'] * (num_players - num_mafia - 1))
    else:
        roles.extend(['citizen'] * (num_players - num_mafia))
    
    random.shuffle(roles)
    return roles


if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    socketio.run(app, debug=True)
