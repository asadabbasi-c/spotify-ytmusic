# Spotify to YouTube Music Migration

Migrate your Spotify liked songs or any playlist into private YouTube Music playlists. Handles hundreds of songs, saves progress, and automatically resumes if interrupted.

## Usage

```bash
# Migrate your liked songs
python migrate.py

# Migrate a specific playlist (URL or ID)
python migrate.py https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M

# Migrate ALL your playlists at once
python migrate.py --all
```

Each Spotify playlist becomes a separate private playlist on YouTube Music with the same name.

## Setup

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

### 2. Spotify API credentials

1. Go to [developer.spotify.com/dashboard](https://developer.spotify.com/dashboard)
2. Click **Create App**
3. Set **Redirect URI** to `http://127.0.0.1:8888/callback`
4. Select **Web API**
5. Copy your **Client ID** and **Client Secret**

### 3. YouTube / Google Cloud credentials

1. Go to [console.cloud.google.com](https://console.cloud.google.com)
2. Create a new project
3. Go to **APIs & Services** > **Library** > enable **YouTube Data API v3**
4. Go to **APIs & Services** > **OAuth consent screen**
   - Choose **External**
   - Add the scope `https://www.googleapis.com/auth/youtube`
   - Add your email as a **test user**
5. Go to **APIs & Services** > **Credentials** > **Create OAuth client ID**
   - Type: **TVs and Limited Input devices**
6. Copy the **Client ID** and **Client Secret**

### 4. Create your `.env` file

Copy the example and fill in your credentials:

```bash
cp .env.example .env
```

```
SPOTIFY_CLIENT_ID=your_spotify_client_id
SPOTIFY_CLIENT_SECRET=your_spotify_client_secret
YT_CLIENT_ID=your_google_client_id.apps.googleusercontent.com
YT_CLIENT_SECRET=your_google_client_secret
```

### 5. Authenticate with YouTube

```bash
ytmusicapi oauth
```

Enter your Google Client ID and Secret when prompted, then open the URL in your browser and complete the login. This creates an `oauth.json` file.

### 6. Run the migration

```bash
python migrate.py
```

On first run, Spotify will open a browser tab for authorization. After that, it runs automatically.

## Quota limits

The YouTube Data API has a daily quota of **10,000 units**. Each song added costs **50 units**, so you can migrate about **200 songs per day**. If you hit the limit, just re-run the script the next day -- it resumes automatically.

## Output files

| File | Description |
|------|-------------|
| `migration.log` | Full run log with timestamps |
| `progress_*.json` | Per-playlist progress files (done / not found / errors) |

## Configuration

All settings are in `.env`:

| Variable | Default | Description |
|----------|---------|-------------|
| `YT_PLAYLIST_NAME` | `Spotify Liked Songs` | Name for the liked songs playlist on YouTube |
| `REQUEST_DELAY` | `1.0` | Seconds between API requests (increase if rate limited) |
| `SPOTIFY_REDIRECT_URI` | `http://127.0.0.1:8888/callback` | Spotify OAuth redirect |

## Tips

- Songs not found are logged separately -- usually very obscure tracks or regional music
- Deleted/removed Spotify tracks show up as empty entries and are skipped
- Run on a stable connection -- the script is resumable but a clean run is faster
- When migrating `--all`, each playlist has its own progress file so they resume independently

## License

MIT
