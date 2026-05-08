#!/usr/bin/env python3
# Copyright (c) 2026 Matthew Housholder
# SPDX-License-Identifier: MIT
"""
YouTube Channel Lookup Tool

A cross-platform command-line tool for looking up YouTube usernames and channel IDs.
Supports bidirectional lookups:
- Username -> Channel ID  
- Channel ID -> Username

Usage:
    youtube-lookup --username <username> [--retry <count>] [--delay <seconds>]
    youtube-lookup --channel-id <channel_id> [--retry <count>] [--delay <seconds>]
"""

import argparse
import sys
import time
import re
import requests
from urllib.parse import quote
from typing import Optional, Dict, Any


DEFAULT_USER_AGENT = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'


class YouTubeLookup:
    def __init__(self, retry_count: int = 1, delay: float = 0.0, user_agent: str = DEFAULT_USER_AGENT, verbose: bool = False):
        """
        Initialize YouTube lookup tool.
        
        Args:
            retry_count: Number of retry attempts for failed requests
            delay: Delay between requests in seconds
            user_agent: User-Agent header to send with requests
            verbose: Print detailed status messages
        """
        self.retry_count = retry_count
        self.delay = delay
        self.verbose = verbose
        self.session = requests.Session()
        self.session.headers.update({'User-Agent': user_agent})

    def _make_request(self, url: str, allow_redirects: bool = True) -> Optional[requests.Response]:
        """
        Make HTTP request with retry logic.
        
        Args:
            url: URL to request
            allow_redirects: Whether to follow redirects
            
        Returns:
            Response object or None if failed
        """
        for attempt in range(self.retry_count):
            try:
                if attempt > 0:
                    if self.verbose:
                        print(f"  Retrying (attempt {attempt + 1}/{self.retry_count}) after {self.delay}s delay...")
                    time.sleep(self.delay)
                    
                response = self.session.get(url, timeout=15, allow_redirects=allow_redirects)
                response.raise_for_status()
                return response
                
            except requests.RequestException as e:
                if attempt == self.retry_count - 1:
                    print(f"Error after {self.retry_count} attempt(s): {e}", file=sys.stderr)
                    return None
                else:
                    if not self.verbose:
                        print(f"Attempt {attempt + 1} failed, retrying in {self.delay}s...", file=sys.stderr)
                    
        return None

    def username_to_channel_id(self, username: str) -> Optional[str]:
        """
        Convert YouTube username to channel ID.
        
        Args:
            username: YouTube username (without @)
            
        Returns:
            Channel ID or None if not found
        """
        # Remove @ prefix if present
        username = username.lstrip('@')
        
        url = f"https://www.youtube.com/@{quote(username)}"
        
        response = self._make_request(url)
        if not response:
            return None
            
        html = response.text
        
        # First try to extract channel ID from og:url meta tag
        og_url_pattern = r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\']https://www\.youtube\.com/channel/([a-zA-Z0-9_-]{24})["\'][^>]*>'
        og_url_match = re.search(og_url_pattern, html)
        if og_url_match:
            channel_id = og_url_match.group(1)
            if self._is_valid_channel_id(channel_id):
                return channel_id
        
        # Fallback: Look for channel ID in other patterns
        patterns = [
            r'"channelId":"([^"]+)"',
            r'"externalId":"([^"]+)"',
            r'/channel/([a-zA-Z0-9_-]{24})',
            r'data-channel-external-id="([^"]+)"'
        ]
        
        for pattern in patterns:
            match = re.search(pattern, html)
            if match:
                channel_id = match.group(1)
                if self._is_valid_channel_id(channel_id):
                    return channel_id
                    
        return None

    def channel_id_to_username(self, channel_id: str) -> Optional[str]:
        """
        Convert YouTube channel ID to username by following the redirect.
        YouTube redirects /channel/<id> to /@username when one exists.
        
        Args:
            channel_id: YouTube channel ID
            
        Returns:
            Username (with @) or None if not found
        """
        if not self._is_valid_channel_id(channel_id):
            print("Invalid channel ID format", file=sys.stderr)
            return None
            
        url = f"https://www.youtube.com/channel/{channel_id}"
        
        response = self._make_request(url, allow_redirects=True)
        if not response:
            return None

        # YouTube redirects /channel/<id> -> /@handle; extract from final URL first
        final_url = response.url
        handle_match = re.search(r'youtube\.com/@([a-zA-Z0-9._-]+)', final_url)
        if handle_match:
            return f"@{handle_match.group(1)}"

        # Fallback: scrape handle from page metadata
        html = response.text
        patterns = [
            r'"canonicalBaseUrl":"/@([^"]+)"',
            r'"canonicalChannelUrl":"https://www\.youtube\.com/@([^"]+)"',
            r'"vanityChannelUrl":"https://www\.youtube\.com/@([^"]+)"',
            r'"handle":"@([^"]+)"',
            r'url":"/@([a-zA-Z0-9._-]+)/featured"',
        ]
        for pattern in patterns:
            match = re.search(pattern, html)
            if match:
                candidate = match.group(1)
                if re.match(r'^[a-zA-Z0-9._-]+$', candidate) and len(candidate) >= 3:
                    return f"@{candidate}"
                    
        return None

    def channel_id_to_videos_feed_url(self, channel_id: str) -> Optional[str]:
        """
        Return the RSS feed URL for videos-only (excludes Shorts) for a channel.
        The playlist ID is derived by replacing the 'UC' prefix with 'UULF'.

        Args:
            channel_id: YouTube channel ID (must start with 'UC')

        Returns:
            Feed URL string or None if the channel ID is invalid
        """
        if not self._is_valid_channel_id(channel_id):
            return None
        playlist_id = 'UULF' + channel_id[2:]
        return f"https://www.youtube.com/feeds/videos.xml?playlist_id={playlist_id}"

    def _is_valid_channel_id(self, channel_id: str) -> bool:
        """
        Validate YouTube channel ID format.
        
        Args:
            channel_id: Channel ID to validate
            
        Returns:
            True if valid format
        """
        # YouTube channel IDs are typically 24 characters, start with UC
        return bool(re.match(r'^UC[a-zA-Z0-9_-]{22}$', channel_id))


def main():
    parser = argparse.ArgumentParser(
        prog='youtube-lookup',
        description='YouTube Channel Lookup Tool — bidirectional lookup between YouTube usernames and channel IDs.',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Look up a channel ID from a username (bare output)
  youtube-lookup --username "MicrosoftCloud"

  # Look up a username from a channel ID (bare output)
  youtube-lookup --channel-id "UCSgzRJMqIiCNtoM6Q7Q9Lqw"

  # Output the channel URL
  youtube-lookup --username "MicrosoftCloud" --url
  youtube-lookup --channel-id "UCSgzRJMqIiCNtoM6Q7Q9Lqw" --url

  # Full verbose output (labels, channel URL, and feed URL)
  youtube-lookup --username "MicrosoftCloud" --verbose

  # Retry up to 5 times with a 2 second delay between attempts
  youtube-lookup --username "MicrosoftCloud" --retry 5 --delay 2.0

  # Use a custom user agent
  youtube-lookup --username "MicrosoftCloud" --user-agent "MyBot/1.0"
        """
    )
    
    # Main action group (mutually exclusive)
    action_group = parser.add_mutually_exclusive_group(required=True)
    action_group.add_argument(
        '--username', '-u',
        help='YouTube username to lookup (with or without @)'
    )
    action_group.add_argument(
        '--channel-id', '-c',
        help='YouTube channel ID to lookup'
    )
    
    # Optional parameters
    parser.add_argument(
        '--retry', '-r',
        type=int,
        default=None,
        help='Number of retry attempts for failed requests'
    )
    parser.add_argument(
        '--delay', '-d',
        type=float,
        default=None,
        help='Delay between retry attempts in seconds'
    )
    parser.add_argument(
        '--verbose', '-v',
        action='store_true',
        help='Show full details including labels, URLs, and feed URL'
    )
    parser.add_argument(
        '--url',
        action='store_true',
        help='Output just the channel URL'
    )
    parser.add_argument(
        '--feed',
        action='store_true',
        help='Output just the RSS feed URL'
    )
    parser.add_argument(
        '--videos-feed',
        action='store_true',
        help='Output just the videos-only RSS feed URL (excludes Shorts)'
    )
    parser.add_argument(
        '--user-agent', '-A',
        default=DEFAULT_USER_AGENT,
        help='User-Agent string to use for requests (default: Chrome browser)'
    )
    
    args = parser.parse_args()
    
    # Initialize lookup tool
    retry_count = args.retry if args.retry is not None else 1
    delay = args.delay if args.delay is not None else 0.0
    lookup = YouTubeLookup(retry_count=retry_count, delay=delay, user_agent=args.user_agent, verbose=args.verbose)
    
    if args.username:
        if args.verbose:
            print(f"Looking up channel ID for username: @{args.username.lstrip('@')}")
        channel_id = lookup.username_to_channel_id(args.username)
        if channel_id:
            if args.verbose:
                print(f"Channel ID:       {channel_id}")
                print(f"Channel URL:      https://www.youtube.com/channel/{channel_id}")
                print(f"Feed URL:         https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
                videos_feed_url = lookup.channel_id_to_videos_feed_url(channel_id)
                print(f"Videos Feed URL:  {videos_feed_url}")
            elif args.url:
                print(f"https://www.youtube.com/channel/{channel_id}")
            elif args.feed:
                print(f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}")
            elif args.videos_feed:
                print(lookup.channel_id_to_videos_feed_url(channel_id))
            else:
                print(channel_id)
        else:
            print("Channel ID not found", file=sys.stderr)
            sys.exit(1)
            
    elif args.channel_id:
        if args.verbose:
            print(f"Looking up username for channel ID: {args.channel_id}")
        username = lookup.channel_id_to_username(args.channel_id)
        if username:
            if args.verbose:
                print(f"Username:         {username}")
                print(f"Channel URL:      https://www.youtube.com/{username}")
                print(f"Feed URL:         https://www.youtube.com/feeds/videos.xml?channel_id={args.channel_id}")
                videos_feed_url = lookup.channel_id_to_videos_feed_url(args.channel_id)
                print(f"Videos Feed URL:  {videos_feed_url}")
            elif args.url:
                print(f"https://www.youtube.com/{username}")
            elif args.feed:
                print(f"https://www.youtube.com/feeds/videos.xml?channel_id={args.channel_id}")
            elif args.videos_feed:
                print(lookup.channel_id_to_videos_feed_url(args.channel_id))
            else:
                print(username)
        else:
            print("Username not found", file=sys.stderr)
            sys.exit(1)


if __name__ == "__main__":
    main()
