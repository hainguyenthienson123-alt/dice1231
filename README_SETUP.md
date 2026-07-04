# Auto Dicer Setup Guide 🚀

Follow these steps to get the bot running on your machine:

## 1. Install Python
If you don't have Python, download and install it from [python.org](https://www.python.org/downloads/).
**IMPORTANT:** Make sure to check the box "Add Python to PATH" during installation.

## 2. Get Your Discord Token
1. Open Discord in your browser and log in.
2. Press `Ctrl + Shift + I` (or `F12`) to open Developer Tools.
3. Go to the **Console** tab.
4. Paste this code and press Enter:
   ```js
   (webpackChunkdiscord_app.push([[''],{},e=>{m=[];for(let t in e.c)m.push(e.c[t])}]),m).find(m=>m?.exports?.default?.getToken!==void 0).exports.default.getToken()
   ```
5. Copy the long string that appears (this is your token). **Don't share it with anyone!**

## 3. Configure the Bot
1. Double-click `run.bat`. It will create a `config.json` file for you if it's missing.
2. Open `config.json` in Notepad.
3. Replace `YOUR_TOKEN_HERE` with your Discord Token.
4. Replace `YOUR_PRIVATE_KEY_HERE` with your LTC Private Key (if you have one).
5. Save the file.

## 4. Play!
Double-click `run.bat` again, and the bot should start! Keep the window open while you want the bot to run.
