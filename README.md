# 🕵️ Mafia Game – Flask Web App

A web-based implementation of the classic social deduction game **Mafia**, built with Python and Flask.  
Players join a virtual room, take on hidden roles, and try to outwit each other through strategy, persuasion, and deception.

## 🎯 Features
- **Real-time gameplay** (room creation, player joining, role assignment)
- **Custom roles**: Mafia, Detective, Doctor, and more
- **Day/Night cycle** with voting system
- **Simple, responsive interface**
- **Flask backend** with HTML/CSS/JS frontend

## 🛠️ Tech Stack
- **Backend**: Python 3, Flask
- **Frontend**: HTML, CSS, JavaScript
- **Data**: Flask session / in-memory storage (or database if configured)
- **WebSocket / AJAX**: For live updates (if enabled)

## 📦 Installation & Setup

1. **Clone the repository**
   ```bash
   git clone https://github.com/yourusername/mafia-game.git
   cd mafia-game
   ```

2. **Create & activate a virtual environment**
   ```bash
   python -m venv venv
   source venv/bin/activate    # macOS/Linux
   venv\Scripts\activate       # Windows
   ```

3. **Install dependencies**
   ```bash
   pip install -r requirements.txt
   ```

4. **Run the app**
   ```bash
   flask run
   ```
   By default, it will be available at:  
   **http://127.0.0.1:5000**

## 🎮 How to Play
1. One player creates a game room and shares the room code.
2. Other players join using the code.
3. Roles are assigned secretly.
4. The game alternates between:
   - **Night**: Special roles act in secret.
   - **Day**: Players discuss and vote out suspects.
5. **Goal**:
   - **Mafia**: Eliminate all non-mafia players.
   - **Town**: Identify and eliminate all mafia members.

## 🤝 Contributing
Pull requests are welcome!  
If you’d like to add new roles, improve the UI, or fix bugs:
1. Fork the repository
2. Create your feature branch (`git checkout -b feature/NewFeature`)
3. Commit changes (`git commit -m 'Add new feature'`)
4. Push to branch (`git push origin feature/NewFeature`)
5. Open a pull request

## 📜 License
This project is licensed under the [MIT License](LICENSE).

---
💡 *Tip: Host it on platforms like Heroku, Railway, or Render for online play.*
