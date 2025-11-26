# Instagram Profile Scraper

Automated Instagram profile scraper using FireRPA (Lamda). Extracts profile information including username, bio, follower count, external links, and screenshots.

## Features

- Search profiles by keyword
- Extract profile data: username, full name, bio, followers, verified status
- Extract external links from bio
- Save profile screenshots
- Export to CSV
- Support for multiple keywords
- Fully configurable via config file
- Handles private accounts

## Requirements

- Android device with root access
- [FireRPA (Lamda)](https://github.com/rev1si0n/lamda) installed on device
- Python 3.7+
- Lamda Python client library

## Installation

1. **Install FireRPA on your Android device**

   Follow the official [FireRPA installation guide](https://device-farm.com/doc/en/)

2. **Clone this repository**

   ```bash
   git clone https://github.com/YOUR_USERNAME/instagram-scraper.git
   cd instagram-scraper
   ```

3. **Install Python dependencies**

   ```bash
   pip install lamda
   ```

4. **Configure the scraper**

   ```bash
   cp config.py.example config.py
   ```

   Edit `config.py` and set your device IP:

   ```python
   DEVICE_IP = "192.168.1.100"  # Your device IP
   ```

## Usage

### Basic Usage

Run the scraper interactively:

```bash
python3 instagram_scraper.py
```

You'll be prompted to enter keywords.

### Command Line Usage

Search for a single keyword:

```bash
python3 instagram_scraper.py travel
```

Search for multiple keywords:

```bash
python3 instagram_scraper.py travel,food,fitness
```

### Multiple Keywords (Interactive)

When prompted, you can enter:
- A single keyword: `travel`
- Multiple keywords separated by comma: `travel, food, lifestyle`
- One keyword at a time (press ENTER without text to finish)

## Configuration

All settings can be adjusted in `config.py`:

| Setting | Description | Default |
|---------|-------------|---------|
| `DEVICE_IP` | Device IP address | `192.168.1.100` |
| `DEVICE_PORT` | Device port | `65000` |
| `OUTPUT_DIR` | Output directory for files | `./output` |
| `MAX_SCROLL` | Maximum scrolls per keyword | `25` |
| `SCREENSHOT_QUALITY` | JPEG quality (1-100) | `85` |

See `config.py.example` for all available options.

## Output

The scraper generates:

1. **CSV files** - `output/instagram_<keyword>_<timestamp>.csv`
   - Username
   - Full name
   - Profile URL
   - Follower count (numeric and text)
   - Verified status
   - Biography
   - External links
   - Screenshot path

2. **Screenshots** - `output/ig_<username>.png`
   - Full profile page screenshot for each profile

## Example Output

```
============================================================
FINAL RESULTS
============================================================

Keywords processed: 1
  - travel

Total statistics:
  Total profiles: 60
  Verified: 3
  With bio: 58
  With external links: 15
  With screenshots: 60
  With errors: 0

CSV files generated: 1
  - output/instagram_travel_20231126_101530.csv
```

## Limitations

- Requires FireRPA/Lamda installed on rooted Android device
- Rate limits: Instagram may block excessive requests
- Private accounts: Limited data available (no bio/posts)
- Bio extraction: Some profiles may have bio in image format (not extractable)

## Troubleshooting

### "Error: config.py not found"
Copy `config.py.example` to `config.py` and configure your device IP.

### "Connection refused"
- Ensure FireRPA is running on the device
- Verify the device IP and port in `config.py`
- Check network connectivity

### "Profile page not loaded"
- Some profiles take longer to load (especially private accounts)
- The scraper will retry automatically
- Check if the profile exists or is accessible

## License

MIT License - See LICENSE file for details

## Disclaimer

This tool is for educational purposes only. Ensure you comply with Instagram's Terms of Service and respect user privacy. The authors are not responsible for misuse of this tool.

## Contributing

Contributions are welcome! Please open an issue or submit a pull request.
