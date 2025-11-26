#!/usr/bin/env python3
from lamda.client import *
import time
import sys
import re
import csv
from datetime import datetime
import os

# Import configuration
try:
    from config import *
except ImportError:
    print("[!] Error: config.py not found!")
    print("[!] Please create config.py from config.py.example")
    sys.exit(1)

# Android keycodes
KEYCODE_BACK = 4


def parse_follower_count(text):
    """Convert follower text to number (e.g. '317 mila' -> 317000)"""
    if not text:
        return 0

    match = re.search(r'([\d,\.]+)\s*([KMB]?)\s*(?:mila|mln|follower|seguito)', text, re.IGNORECASE)
    if not match:
        return 0

    num_str = match.group(1).replace(',', '.')
    multiplier_str = match.group(2).upper()

    try:
        num = float(num_str)
    except:
        return 0

    if 'mila' in text.lower():
        return int(num * 1000)
    elif 'mln' in text.lower():
        return int(num * 1000000)

    multipliers = {'K': 1000, 'M': 1000000, 'B': 1000000000}
    multiplier = multipliers.get(multiplier_str, 1)

    return int(num * multiplier)


def is_account_tab_active(d):
    """Verify that the Account tab is active by checking for profiles"""
    try:
        xml = d.dump_window_hierarchy().getvalue().decode('utf-8')
        verify_pattern = r'text="([^"]+)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_username"'
        found_profiles = re.findall(verify_pattern, xml)
        return len(found_profiles) > 0
    except:
        return False


def is_profile_page(d):
    """Verify that we are on an individual profile page (including private)"""
    try:
        xml = d.dump_window_hierarchy().getvalue().decode('utf-8')

        # Profile page indicators:
        # 1. Presence of bio or follow button
        has_bio = bool(re.search(r'resource-id="com\.instagram\.android:id/profile_user_info_compose_view"', xml))
        has_follow_btn = bool(re.search(r'text="(?:Follow|Following|Segui|Message)"', xml))

        # 2. Presence of Post/Reels tabs (profile indicator)
        has_post_tabs = bool(re.search(r'content-desc="(?:Posts?|Reels?|Tagged)"', xml))

        # 3. Private account - specific check
        is_private = bool(re.search(r'text="(?:Questo account è privato|This account is private)"', xml))

        # 4. Should NOT have search results list
        has_search_results = bool(re.search(r'resource-id="com\.instagram\.android:id/row_search_user_username"', xml))

        # Valid profile if:
        # - (has bio/follow button AND post tabs) OR is private
        # - AND does NOT have search results
        is_valid_profile = ((has_bio or has_follow_btn) and has_post_tabs) or is_private
        return is_valid_profile and not has_search_results
    except Exception as e:
        print(f"    [!] Profile verification error: {e}")
        return False


def navigate_to_profile(d, username, max_retries=3):
    """Navigate to specific profile from search results"""
    for attempt in range(max_retries):
        try:
            # Scroll a bit to find the profile if not visible
            # First verify if it's already visible
            if not d(text=username, resourceId="com.instagram.android:id/row_search_user_username").exists():
                # Try scrolling down a bit to find it
                for scroll_attempt in range(5):
                    d.swipe(Point(x=500, y=1200), Point(x=500, y=800))
                    time.sleep(0.5)
                    if d(text=username, resourceId="com.instagram.android:id/row_search_user_username").exists():
                        break

            # Find and click on profile row
            # Search by username in specific resource-id
            if d(text=username, resourceId="com.instagram.android:id/row_search_user_username").exists():
                print(f"    -> Click on profile @{username}")
                d(text=username, resourceId="com.instagram.android:id/row_search_user_username").click()
                time.sleep(1)

                # Verify we're on profile page (max 3 attempts)
                for verify_attempt in range(3):
                    if is_profile_page(d):
                        print(f"    ✓ Profile page loaded")
                        return True, "Success"
                    time.sleep(0.5)

                print(f"    ✗ Profile page not verified")
                # Go back if we failed
                d.press_keycode(KEYCODE_BACK)
                time.sleep(1)
                return False, "Profile page not loaded"

            else:
                print(f"    ✗ Profile @{username} not found after scroll")
                return False, "Profile not found in list"

        except Exception as e:
            if attempt < max_retries - 1:
                print(f"    [!] Navigation error, retrying... ({e})")
                time.sleep(2)
                continue
            return False, str(e)

    return False, "Max retries exceeded"


def extract_bio(xml):
    """Extract biography from profile"""
    # Pattern 1: Search for TextView inside MetaComposeView
    # Bio is in a TextView with bounds=[42,538][1038,731] approximately
    bio_pattern1 = r'resource-id="com\.instagram\.android:id/profile_user_info_compose_view"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
    compose_match = re.search(bio_pattern1, xml)

    if compose_match:
        # Extract MetaComposeView coordinates
        x1, y1, x2, y2 = compose_match.groups()

        # Search for TextView with text within that area (±50px tolerance)
        # Attribute order: text="..." ... class="..." ... bounds="..."
        bio_pattern2 = r'text="([^"]{10,2000})"[^>]*class="android\.widget\.TextView"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"'
        for match in re.finditer(bio_pattern2, xml):
            text = match.group(1)
            tx1, ty1, tx2, ty2 = match.group(2), match.group(3), match.group(4), match.group(5)

            # Verify that the TextView is inside or near MetaComposeView
            if abs(int(tx1) - int(x1)) < 50 and abs(int(ty1) - int(y1)) < 50:
                # Clean bio from emoji codes and newlines
                bio_text = text.replace('&#10;', '\n')
                # Decode HTML entities
                import html
                bio_text = html.unescape(bio_text)
                return bio_text.strip()

    # Pattern 2: Fallback - search for TextView with long text near y=538
    bio_pattern3 = r'class="android\.widget\.TextView"[^>]*text="([^"]{30,2000})"[^>]*bounds="\[\d+,(\d+)\]\[\d+,\d+\]"'
    for match in re.finditer(bio_pattern3, xml):
        text = match.group(1)
        y_pos = int(match.group(2))

        # Bio typically between y=500 and y=800
        if 450 < y_pos < 850:
            # Exclude buttons and UI elements
            if not any(skip in text for skip in ['Edit', 'Share', 'Modifica', 'Condividi', 'Segui', 'Follow', 'Message', 'Messaggio']):
                import html
                return html.unescape(text.replace('&#10;', '\n')).strip()

    return ""


def extract_external_links(xml):
    """Extract external links from bio"""
    links = []

    # Specific pattern: Button with resource-id text_view (main link)
    main_link_pattern = r'resource-id="com\.instagram\.android:id/text_view"[^>]*text="([^"]+)"'
    main_links = re.findall(main_link_pattern, xml)
    links.extend(main_links)

    # Pattern 1: Complete URLs (http/https)
    url_pattern = r'text="(https?://[^"\s]+)"'
    links.extend(re.findall(url_pattern, xml))

    # Pattern 2: Short URL (bit.ly, linktr.ee, etc.)
    short_url_pattern = r'text="([a-z0-9\-]+\.(?:ly|me|co|link|ee|page|bio)/[^"\s]+)"'
    links.extend(re.findall(short_url_pattern, xml, re.IGNORECASE))

    # Pattern 3: Domains without http
    domain_pattern = r'text="((?:www\.)?[a-z0-9\-]+\.(?:com|net|org|io|co)[^"\s/]*)"'
    potential_links = re.findall(domain_pattern, xml, re.IGNORECASE)

    # Filter to avoid false positives
    for link in potential_links:
        if not any(skip in link.lower() for skip in ['instagram', 'facebook', 'android', 'systemui']) and link not in links:
            links.append(link)

    # Remove duplicates maintaining order
    seen = set()
    unique_links = []
    for link in links:
        if link not in seen:
            seen.add(link)
            unique_links.append(link)

    return unique_links


def screenshot_profile_image(d, username, output_dir=None):
    """Cattura screenshot dell'immagine profilo"""
    if output_dir is None:
        output_dir = OUTPUT_DIR

    try:
        # Create output directory if it doesn't exist
        os.makedirs(output_dir, exist_ok=True)

        # Attesa ridotta - profilo carica velocemente
        time.sleep(0.5)

        # Screenshot completo
        screenshot = d.screenshot(quality=SCREENSHOT_QUALITY)

        # Salva come ig_username.png
        filepath = os.path.join(output_dir, f"ig_{username}.png")
        screenshot.save(filepath)

        # Verifica che il file sia stato creato e non sia troppo piccolo
        if os.path.exists(filepath) and os.path.getsize(filepath) > 10000:
            return filepath
        else:
            return None
    except Exception as e:
        print(f"    [!] Screenshot error: {e}")
        return None


def extract_profile_data(d, username):
    """Extract all data from individual profile"""
    profile_data = {
        'bio': '',
        'external_links': [],
        'image_path': None,
        'error': None,
    }

    try:
        # Dump XML
        xml = d.dump_window_hierarchy().getvalue().decode('utf-8')

        # Extract bio
        bio = extract_bio(xml)
        profile_data['bio'] = bio
        if bio:
            print(f"    ✓ Bio: {bio[:50]}{'...' if len(bio) > 50 else ''}")

        # Extract links
        links = extract_external_links(xml)
        profile_data['external_links'] = links
        if links:
            print(f"    ✓ Links: {', '.join(links)}")

        # Screenshot profile
        image_path = screenshot_profile_image(d, username)
        profile_data['image_path'] = image_path
        if image_path:
            print(f"    ✓ Screenshot saved: {image_path}")
        else:
            print(f"    ✗ Screenshot failed")

    except Exception as e:
        profile_data['error'] = str(e)
        print(f"    [!] Extraction error: {e}")

    return profile_data


def return_to_account_tab(d, max_retries=3):
    """Return to Account tab from profile page"""
    for attempt in range(max_retries):
        try:
            print(f"    -> Back button (attempt {attempt+1}/{max_retries})")
            d.press_keycode(KEYCODE_BACK)
            time.sleep(1)

            # Verify we're back in Account tab
            if is_account_tab_active(d):
                print(f"    ✓ Returned to Account tab")
                return True

            # If not in Account tab, we might be in general search
            # Try clicking on Account tab again
            if d(className="android.widget.Button", text="Account").exists():
                print(f"    -> Click on Account tab")
                d(className="android.widget.Button", text="Account").click()
                time.sleep(2)

                if is_account_tab_active(d):
                    print(f"    ✓ Account tab reactivated")
                    return True

        except Exception as e:
            print(f"    [!] Return error: {e}")
            if attempt < max_retries - 1:
                time.sleep(1)
                continue

    print(f"    [!] ERROR: Cannot return to Account tab")
    return False


def extract_profiles_advanced(d, keyword, max_scroll=25):
    """
    Extract Instagram profiles using advanced method:
    1. Search for keyword
    2. Click on first result (magnifying glass)
    3. Switch to "Account" tab
    4. Scroll and extract all available data
    """

    print(f"[*] Closing Instagram (force-stop)...")
    app = d.application("com.instagram.android")
    app.stop()
    time.sleep(2)

    print(f"[*] Starting Instagram...")
    app.start()
    time.sleep(6)

    print(f"[*] Opening search...")
    search_tab_clicked = False
    for i in range(3):
        if d(resourceId="com.instagram.android:id/search_tab").exists():
            d(resourceId="com.instagram.android:id/search_tab").click()
            search_tab_clicked = True
            break
        elif d(descriptionContains="Search").exists():
            d(descriptionContains="Search").click()
            search_tab_clicked = True
            break
        time.sleep(2)

    if search_tab_clicked:
        time.sleep(3)
    else:
        print("[!] Search tab not found, continuing...")

    print(f"[*] Input keyword: {keyword}")
    search_field = None
    for i in range(5):
        if d(resourceId="com.instagram.android:id/action_bar_search_edit_text").exists():
            search_field = d(resourceId="com.instagram.android:id/action_bar_search_edit_text")
            break
        elif d(className="android.widget.EditText").exists():
            search_field = d(className="android.widget.EditText")
            break
        print(f"  Waiting for search field... ({i+1}/5)")
        time.sleep(2)

    if not search_field:
        print("[!] Search field not found after 5 attempts!")
        return []

    search_field.click()
    time.sleep(1)
    search_field.set_text(keyword)
    time.sleep(3)

    print(f"[*] Click on first result (magnifying glass)...")
    if d(text=keyword).exists():
        d(text=keyword).get(0).click()
        time.sleep(3)
        print("[+] Click performed on first result")
    else:
        print("[!] First result not found, continuing anyway...")

    print(f"[*] Switch to 'Account' tab...")
    tab_clicked = False

    for attempt in range(5):
        print(f"  Attempt {attempt+1}/5...")

        if d(className="android.widget.Button", text="Account").exists():
            print("    -> Click on Button.Account...")
            d(className="android.widget.Button", text="Account").click()
            time.sleep(3)
        elif d(text="Account").exists():
            print("    -> Click on text='Account'...")
            d(text="Account").click()
            time.sleep(3)
        else:
            print("    -> Click fixed coordinates (316, 283)...")
            d.click(Point(x=316, y=283))
            time.sleep(3)

        xml_check = d.dump_window_hierarchy().getvalue().decode('utf-8')
        verify_pattern = r'text="([^"]+)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_username"'
        found_profiles = re.findall(verify_pattern, xml_check)

        if len(found_profiles) > 0:
            print(f"    ✓ Account tab ACTIVE! ({len(found_profiles)} profiles visible)")
            tab_clicked = True
            break
        else:
            print(f"    ✗ No profiles visible, retrying...")
            time.sleep(1)

    if not tab_clicked:
        print("[!] ERROR: Account tab not selected correctly!")
        print("[!] Script will continue but results will be limited")
        time.sleep(2)

    print(f"[*] Starting profile extraction...")
    profiles = []
    seen_usernames = set()
    no_new_count = 0

    for scroll_idx in range(max_scroll):
        print(f"[*] Scroll {scroll_idx + 1}/{max_scroll}...")

        xml_obj = d.dump_window_hierarchy()
        xml = xml_obj.getvalue().decode('utf-8')

        username_pattern = r'text="([^"]+)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_username"|resource-id="com\.instagram\.android:id/row_search_user_username"[^>]*text="([^"]+)"'
        usernames_raw = re.findall(username_pattern, xml)
        usernames = [u[0] if u[0] else u[1] for u in usernames_raw]

        fullname_pattern = r'text="([^"]*)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_fullname"|resource-id="com\.instagram\.android:id/row_search_user_fullname"[^>]*text="([^"]*)"|resource-id="com\.instagram\.android:id/row_search_user_fullname"[^>]*content-desc="([^"]*)"'
        fullnames_raw = re.findall(fullname_pattern, xml)
        fullnames = [f[0] if f[0] else (f[1] if f[1] else f[2]) for f in fullnames_raw]

        subtitle_pattern = r'text="([^"]+)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_secondary_subtitle"|resource-id="com\.instagram\.android:id/row_search_user_secondary_subtitle"[^>]*text="([^"]+)"'
        subtitles_raw = re.findall(subtitle_pattern, xml)
        subtitles = [s[0] if s[0] else s[1] for s in subtitles_raw]

        verified_usernames = set()
        verified_direct = re.findall(
            r'text="([^"]+)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_username"[^>]*\n.*?content-desc="[^"]*[Vv]erified[^"]*"',
            xml,
            re.MULTILINE
        )
        verified_usernames.update(verified_direct)

        verified_badges = re.findall(
            r'content-desc="[^"]*[Vv]erified[^"]*"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            xml
        )
        username_positions = re.findall(
            r'text="([^"]+)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_username"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            xml
        )

        for badge_bounds in verified_badges:
            badge_y = (int(badge_bounds[1]) + int(badge_bounds[3])) // 2
            for username, x1, y1, x2, y2 in username_positions:
                user_y = (int(y1) + int(y2)) // 2
                if abs(user_y - badge_y) < 150:
                    verified_usernames.add(username)

        max_len = max(len(usernames), len(fullnames), len(subtitles))

        for i in range(max_len):
            username = usernames[i] if i < len(usernames) else ""
            fullname = fullnames[i] if i < len(fullnames) else ""
            subtitle = subtitles[i] if i < len(subtitles) else ""

            if username and username not in seen_usernames:
                follower_text = ""
                follower_num = 0
                if subtitle:
                    follower_match = re.search(
                        r'([\d,\.]+[KMB]?\s*(?:mila|mln|follower|seguito)[^"]*)',
                        subtitle,
                        re.IGNORECASE
                    )
                    if follower_match:
                        follower_text = follower_match.group(1).strip()
                        follower_num = parse_follower_count(follower_text)

                is_verified = username in verified_usernames

                profile = {
                    'username': username,
                    'fullname': fullname,
                    'url': f"https://instagram.com/{username}",
                    'followers_text': follower_text,
                    'followers_count': follower_num,
                    'verified': is_verified,
                    'subtitle': subtitle,
                    'bio': '',
                    'external_links': [],
                    'image_path': None,
                    'extraction_error': None,
                }

                profiles.append(profile)
                seen_usernames.add(username)

                verified_badge = " ✓" if is_verified else ""
                print(f"  [+] @{username}{verified_badge}")
                if follower_text:
                    print(f"      {follower_text} ({follower_num:,})")

        d.swipe(Point(x=500, y=1500), Point(x=500, y=600))
        time.sleep(SCROLL_DELAY)

        # Controllo terminazione solo dopo scroll 10 per dare tempo di caricare
        if scroll_idx > SCROLL_CHECK_START:
            prev_count = len(profiles)
            time.sleep(NO_NEW_WAIT_TIME)  # Attesa per caricamento nuovi profili

            # Ricontrolla dopo l'attesa
            xml_obj_check = d.dump_window_hierarchy()
            xml_check = xml_obj_check.getvalue().decode('utf-8')
            username_pattern_check = r'text="([^"]+)"[^>]*resource-id="com\.instagram\.android:id/row_search_user_username"|resource-id="com\.instagram\.android:id/row_search_user_username"[^>]*text="([^"]+)"'
            usernames_raw_check = re.findall(username_pattern_check, xml_check)
            usernames_check = [u[0] if u[0] else u[1] for u in usernames_raw_check]

            new_after_wait = 0
            for username in usernames_check:
                if username and username not in seen_usernames:
                    seen_usernames.add(username)
                    profiles.append({
                        'username': username,
                        'fullname': '',
                        'url': f"https://instagram.com/{username}",
                        'followers_text': '',
                        'followers_count': 0,
                        'verified': False,
                        'subtitle': '',
                        'bio': '',
                        'external_links': [],
                        'image_path': None,
                        'extraction_error': None,
                    })
                    new_after_wait += 1
                    print(f"  [+] @{username} (dopo attesa)")

            if new_after_wait > 0:
                no_new_count = 0  # Reset counter
            else:
                no_new_count += 1
                if no_new_count >= NO_NEW_PROFILES_THRESHOLD:  # scroll consecutivi senza nuovi
                    print(f"[*] Stop: {NO_NEW_PROFILES_THRESHOLD} consecutive scrolls without new profiles")
                    break

    return profiles


def extract_individual_profiles(d, profiles):
    """
    Open each profile individually and extract bio, links, screenshot
    CRITICAL: Maintain synchronization with Account tab
    """
    print(f"\n{'='*60}")
    print(f"[*] PHASE 2: Extract individual details")
    print(f"{'='*60}\n")

    # CRITICAL: Return to Account tab if we're on a profile
    print("[*] Verify position and return to Account tab...")

    # Click back button in Instagram if it exists
    if d(resourceId="com.instagram.android:id/left_action_bar_buttons").exists():
        print("  -> Click back button in action bar")
        d(resourceId="com.instagram.android:id/left_action_bar_buttons").click()
        time.sleep(2)

    # Fallback: use phone back button
    if not is_account_tab_active(d):
        print("  -> Use phone back button")
        d.press_keycode(KEYCODE_BACK)
        time.sleep(2)

    # Verify we're in Account tab
    if is_account_tab_active(d):
        print("  ✓ Positioned in Account tab")
    else:
        print("  [!] WARNING: We may not be in Account tab")

    # CRITICAL: Scroll completely up to make all profiles accessible
    print("[*] Scroll up to access all profiles...")
    for i in range(12):  # Increased to 12 swipes
        d.swipe(Point(x=500, y=400), Point(x=500, y=1500))
        time.sleep(0.5)
    print("[+] Positioning completed\n")

    total = len(profiles)
    success_count = 0
    failed_count = 0

    for idx, profile in enumerate(profiles):
        username = profile['username']
        print(f"\n[{idx+1}/{total}] Profile: @{username}")
        print("-" * 40)

        # Navigation to profile
        success, msg = navigate_to_profile(d, username)
        if not success:
            print(f"  [!] Navigation failed: {msg}")
            profile['extraction_error'] = f"Navigation failed: {msg}"
            failed_count += 1
            time.sleep(1)
            continue

        # Extract data
        profile_data = extract_profile_data(d, username)
        profile.update(profile_data)

        if profile_data['error']:
            print(f"  [!] Extraction error: {profile_data['error']}")
            failed_count += 1
        else:
            success_count += 1

        # Return to Account tab - CRITICAL
        if not return_to_account_tab(d):
            print(f"  [!] CRITICAL ERROR: Cannot return to Account tab")
            print(f"  [!] Stopping extraction to avoid context loss")
            failed_count += (total - idx - 1)
            break

        # Cooldown between profiles
        time.sleep(PROFILE_COOLDOWN)

    print(f"\n{'='*60}")
    print(f"[*] Extraction completed:")
    print(f"    Successes: {success_count}/{total}")
    print(f"    Failed: {failed_count}/{total}")
    print(f"{'='*60}\n")

    return profiles


def save_to_csv(profiles, keyword):
    """Save results to CSV with extended fields"""
    # Create output directory if it doesn't exist
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"instagram_{keyword}_{timestamp}.csv"
    filepath = os.path.join(OUTPUT_DIR, filename)

    with open(filepath, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'username', 'fullname', 'url', 'followers_text',
            'followers_count', 'verified', 'subtitle',
            'bio', 'external_links', 'image_path', 'extraction_error'
        ])
        writer.writeheader()

        for p in profiles:
            # Converti lista link in stringa separata da virgole
            links_str = ', '.join(p.get('external_links', []))

            writer.writerow({
                'username': p['username'],
                'fullname': p['fullname'],
                'url': p['url'],
                'followers_text': p['followers_text'],
                'followers_count': p['followers_count'],
                'verified': 'Yes' if p['verified'] else 'No',
                'subtitle': p['subtitle'],
                'bio': p.get('bio', ''),
                'external_links': links_str,
                'image_path': p.get('image_path', ''),
                'extraction_error': p.get('extraction_error', ''),
            })

    return filepath


def main():
    print("=" * 60)
    print("Instagram Profile Scraper")
    print("Extracts: username, followers, bio, links, screenshot")
    print("=" * 60)

    # Connessione
    print(f"\n[*] Connecting to device {DEVICE_IP}:{DEVICE_PORT}...")
    try:
        d = Device(DEVICE_IP)
        info = d.device_info()
        print(f"[+] Connected: {info.productName} (Android {info.sdkInt})")
    except Exception as e:
        print(f"[!] Connection error: {e}")
        sys.exit(1)

    # Keyword(s)
    keywords = []
    if len(sys.argv) > 1:
        # From command line: supports multiple keywords separated by comma
        keywords = [k.strip() for k in ' '.join(sys.argv[1:]).split(',') if k.strip()]
    else:
        # Interactive input
        print("\n" + "=" * 60)
        print("KEYWORD INPUT")
        print("=" * 60)
        print("You can enter:")
        print("  - Single keyword: travel")
        print("  - Multiple keywords separated by comma: travel, food, lifestyle")
        print("  - One keyword at a time (press ENTER with no text to finish)")
        print("=" * 60)

        user_input = input("\n[?] Keyword to search: ").strip()

        if not user_input:
            print("[!] No keyword entered!")
            sys.exit(1)

        # Check if there are commas (multiple keywords)
        if ',' in user_input:
            keywords = [k.strip() for k in user_input.split(',') if k.strip()]
        else:
            keywords = [user_input]

            # Ask if they want to add more keywords
            while True:
                altra = input("[?] Another keyword? (press ENTER to finish): ").strip()
                if not altra:
                    break
                keywords.append(altra)

    if not keywords:
        print("[!] No valid keywords!")
        sys.exit(1)

    print(f"\n[+] Keywords to process: {', '.join(keywords)}")
    print(f"[+] Total: {len(keywords)} searches\n")

    # Process each keyword
    all_profiles = []
    all_csv_paths = []

    for idx, keyword in enumerate(keywords, 1):
        print(f"\n{'#'*60}")
        print(f"# KEYWORD {idx}/{len(keywords)}: '{keyword}'")
        print(f"{'#'*60}\n")

        # PHASE 1: Extract profile list
        print(f"{'='*60}")
        print(f"[*] PHASE 1: Search and extract profile list")
        print(f"{'='*60}\n")
        print(f"[*] Keyword: '{keyword}'")
        print("-" * 60)

        profiles = extract_profiles_advanced(d, keyword, max_scroll=MAX_SCROLL)

        if not profiles:
            print(f"\n[!] No profiles found for '{keyword}'")
            if idx < len(keywords):
                print(f"[*] Moving to next keyword...\n")
            continue

        print(f"\n[+] Found {len(profiles)} profiles in search")

        # PHASE 2: Extract individual details
        profiles = extract_individual_profiles(d, profiles)

        # Save CSV for this keyword
        csv_path = save_to_csv(profiles, keyword)
        print(f"[+] CSV saved: {csv_path}")

        all_profiles.extend(profiles)
        all_csv_paths.append(csv_path)

        # Pausa tra keyword diverse
        if idx < len(keywords):
            print(f"\n[*] Pause before next keyword...")
            time.sleep(KEYWORD_PAUSE)

    # Final global statistics
    print("\n" + "=" * 60)
    print(f"FINAL GLOBAL RESULTS")
    print("=" * 60 + "\n")

    if not all_profiles:
        print("[!] No profiles extracted from any keyword")
        sys.exit(0)

    print(f"Keywords processed: {len(keywords)}")
    print(f"  - {', '.join(keywords)}")
    print()

    verified_count = sum(1 for p in all_profiles if p['verified'])
    with_bio = sum(1 for p in all_profiles if p.get('bio'))
    with_links = sum(1 for p in all_profiles if p.get('external_links'))
    with_screenshot = sum(1 for p in all_profiles if p.get('image_path'))
    with_errors = sum(1 for p in all_profiles if p.get('extraction_error'))

    print(f"Total statistics:")
    print(f"  Total profiles: {len(all_profiles)}")
    print(f"  Verified: {verified_count}")
    print(f"  With bio: {with_bio}")
    print(f"  With external links: {with_links}")
    print(f"  With screenshot: {with_screenshot}")
    print(f"  With errors: {with_errors}")
    print()

    # Generated CSV files
    print(f"CSV files generated: {len(all_csv_paths)}")
    for csv_path in all_csv_paths:
        print(f"  - {csv_path}")
    print()

    # Sample extracted data
    if len(all_profiles) > 0:
        print("Sample extracted data (first 3 profiles):")
        for idx, p in enumerate(all_profiles[:3], 1):
            verified_badge = " ✓" if p['verified'] else ""
            print(f"\n{idx}. @{p['username']}{verified_badge}")
            if p['fullname']:
                print(f"   Name: {p['fullname']}")
            if p['followers_count'] > 0:
                print(f"   Followers: {p['followers_count']:,}")
            if p.get('bio'):
                bio_preview = p['bio'][:80] + "..." if len(p['bio']) > 80 else p['bio']
                print(f"   Bio: {bio_preview}")
            if p.get('external_links'):
                print(f"   Links: {', '.join(p['external_links'])}")
            if p.get('image_path'):
                print(f"   Screenshot: {p['image_path']}")
            print(f"   URL: {p['url']}")

    print(f"\n{'='*60}")
    print(f"Scraping completed successfully!")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
