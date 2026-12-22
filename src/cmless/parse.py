#!/usr/bin/env python3
import re
from typing import Any

from .models import Author, Collection, Exhibit, PrimarySourceSet

# What a bad file can raise: unreadable or invalid text, a failed
# "is this a cmless file" assert, or pydantic validation (a ValueError)
_PARSE_ERRORS = (AssertionError, OSError, ValueError)


def parse_cmless(file: str) -> dict[str, Any]:
    with open(file, "r", encoding="utf-8") as f:
        md = f.read()
    md = md.lstrip()  # Remove leading whitespace
    assert md.startswith("#"), "This is not a valid cmless file"

    md = md.replace("’", "'")  # Replace curly apostrophes with straight ones
    md = md.replace("\\_", "_")  # Replace escaped underscores with plain ones
    # md = re.sub(
    #     r"(?<!\n)\n(?!\\n)", " ", md
    # )  # Replace newlines that aren't escaped with spaces

    # Extract title from first H1
    title_match = re.search(r"^# (.*)", md)
    title = title_match.group(1).strip() if title_match else ""

    # Split by H2 sections - use word boundary to capture just the heading text
    pattern = r"^## (.+?)(?=\s|$)"
    parts = re.split(pattern, md, flags=re.MULTILINE)

    # Initialize results with title
    results: dict[str, Any] = {"Title": title}

    # Split the first part to get the header
    header = parts[0].split("\n")[1:]
    # Join header lines into a single string
    header = " ".join(header).strip()
    # If the header can be parsed as an integer, it is the Page number
    try:
        results["Page"] = int(header)
    except ValueError:
        pass

    # Add filename as slug - replace spaces with dashes and convert to lowercase
    slug = file.split("/")[-1].replace(".md", "").replace(" ", "-").lower()
    results["Slug"] = slug

    # Process the split parts - skip the first part (before first H2) and pair section names with content
    for i in range(1, len(parts), 2):
        if i + 1 < len(parts):
            section_name = parts[i].strip()
            section_content = parts[i + 1].lstrip().rstrip()
            results[section_name] = section_content or None

    return results


def parse_collections(directory):
    """
    Parses all cmless files in the given collections directory

    :param directory: The directory to parse
    :return: A dictionary of parsed cmless files
    """
    from os import listdir, path

    results = []
    files = [f for f in listdir(directory) if f.endswith(".md")]
    for file in files:
        try:
            parsed = parse_cmless(path.join(directory, file))
            parsed["Slug"] = file.replace(".md", "")
            # Validate with Collection model
            parsed = Collection(**parsed)
        except _PARSE_ERRORS as e:
            print(f"Error parsing {file}: {e}")
            continue

        results.append(parsed)
    return results


def parse_exhibits(directory: str) -> list[Exhibit]:
    """
    Parses all cmless exhibits in the given directory

    :param directory: The directory to parse
    :return: A list of Exhibit pages
    """
    from os import listdir, path

    exhibits = []
    files = [f for f in listdir(directory) if f.endswith(".md")]
    for file in files:
        slug = file.replace(".md", "")
        try:
            parsed = parse_cmless(path.join(directory, file))
            parsed["Page"] = parsed.get("Page", 0)
            parsed["Slug"] = slug
            # Validate with Exhibit model
            exhibit = Exhibit(**parsed)
            if path.isdir(path.join(directory, slug)):
                print("Parsing exhibit directory:", slug)
                exhibit_path = path.join(directory, slug)
                exhibit_files = [f for f in listdir(exhibit_path) if f.endswith(".md")]

                for page in exhibit_files:
                    try:
                        parsed = parse_cmless(path.join(directory, slug, page))
                        parsed["Slug"] = page.replace(".md", "")
                        # Validate with Exhibit model
                        child_page = Exhibit(**parsed)
                        if exhibit.children is None:
                            exhibit.children = []
                        exhibit.children.append(child_page)
                    except _PARSE_ERRORS as x:
                        print(f"Error parsing {slug}/{page}: {x}")
                        continue
            if exhibit.children:
                exhibit.children.sort(
                    key=lambda x: (x.page if x.page is not None else -1)
                )
            exhibits.append(exhibit)

        except _PARSE_ERRORS as e:
            print(f"Error parsing {slug}: {e}")
            continue

    return exhibits


def _parse_primary_source_set(file: str, slug: str) -> PrimarySourceSet:
    parsed = parse_cmless(file)
    parsed["Slug"] = slug
    # Some files have stray punctuation in headings, e.g. "## Cover."
    parsed = {k.rstrip("."): v for k, v in parsed.items()}
    return PrimarySourceSet(**parsed)


def parse_primary_source_sets(directory: str) -> list[PrimarySourceSet]:
    """
    Parses all primary source sets in the given directory.

    Each set's clips are the pages in the same-named subdirectory and are
    returned as its children, ordered by their numeric filename prefix
    (e.g. 2-abc.md comes before 10-xyz.md).

    :param directory: The directory to parse
    :return: A list of PrimarySourceSet objects
    """
    from os import listdir, path

    def clip_order(clip: PrimarySourceSet) -> int:
        prefix = clip.slug.split("-")[0]
        return int(prefix) if prefix.isdigit() else 0

    source_sets = []
    for file in sorted(f for f in listdir(directory) if f.endswith(".md")):
        slug = file.removesuffix(".md")
        try:
            source_set = _parse_primary_source_set(path.join(directory, file), slug)
        except _PARSE_ERRORS as e:
            print(f"Error parsing {slug}: {e}")
            continue

        clips_path = path.join(directory, slug)
        if path.isdir(clips_path):
            clips = []
            for clip_file in sorted(
                f for f in listdir(clips_path) if f.endswith(".md")
            ):
                clip_slug = clip_file.removesuffix(".md")
                try:
                    clips.append(
                        _parse_primary_source_set(
                            path.join(clips_path, clip_file), clip_slug
                        )
                    )
                except _PARSE_ERRORS as e:
                    print(f"Error parsing {slug}/{clip_slug}: {e}")
            if clips:
                source_set.children = sorted(clips, key=clip_order)
        source_sets.append(source_set)

    return source_sets


def parse_cmless_thumbnail(markdown_string: str) -> list[dict[str, str]]:
    """
    Parse a markdown string containing cmless images into a list of objects.

    Args:
        markdown_string (str): The markdown string to parse

    Returns:
        List[Dict[str, str]]: List of dictionaries with 'title' and 'image_url' keys
    """
    # Pattern to match ![title](url)
    pattern = r"\!\[([^\]]*)\]\(([^\)]*)\)"
    matches = re.findall(pattern, markdown_string)

    cmless_images = []
    for match in matches:
        title, url = match
        cmless_images.append({"title": title.strip(), "url": url.strip().split(" ")[0]})

    return cmless_images


def parse_featured_markdown(markdown_string: str) -> list[dict[str, str | None]]:
    """
    Parse a markdown string containing featured items into a list of objects.

    Expected format: [![title](image_url)](link_url)

    Args:
        markdown_string (str): The markdown string to parse

    Returns:
        List[Dict[str, str | None]]: List of dictionaries with 'title', 'guids',
        and 'start_time' (None when the link has no time) keys
    """
    # Pattern to match [![title](image_url)](link_url)
    pattern = r"\[\!\[([^\]]*)\]\(([^\)]*)\)\]\(([^\)]*)\)"

    matches = re.findall(pattern, markdown_string)

    featured_items = []
    for match in matches:
        title, _image_url, link_url = match
        guid = link_url.split("/")[-1].split("#")[0]  # Extract guid from link_url
        start_time = link_url.split("#at_")[-1] if "#at_" in link_url else None
        featured_items.append(
            {
                "title": title.strip(),
                # 'thumbnail': _image_url.strip(),
                "guids": guid.strip(),
                "start_time": (
                    start_time.strip().replace("_s", "") if start_time else None
                ),
            }
        )

    return featured_items


def parse_records_markdown(markdown_string: str) -> list[str]:
    """
    Parse a markdown string containing records into a list of record guids.

    Expected format:
        - [](/catalog/guid)

    Args:
        markdown_string (str): The markdown string to parse

    Returns:
        List[str]: List of record guids
    """
    # Pattern to match [Record Title](record_url)
    # GUIDs are either cpb-aacip-<id> or cpb-aacip_<id>
    pattern = r"- \[.*?\]\(/catalog/(cpb-aacip[-_][a-zA-Z0-9_-]+)\)"
    return re.findall(pattern, markdown_string)


def parse_authors_markdown(markdown_string: str) -> list[Author]:
    """
    Parse a markdown string containing authors into a list of author names.

    Expected format:
        - <img src="url/to/source"/>
          <a class="name">Author Name</a>
          <a class="title">Author Title</a>

    Args:
        markdown_string (str): The markdown string to parse

    Returns:
        List[Author]: List of Author objects
    """
    # Pattern to match - Author Name
    from bs4 import BeautifulSoup, Tag

    parts = markdown_string.split("\n- ")
    authors = []
    for part in parts:
        soup = BeautifulSoup(part, "html.parser")
        author_tag = soup.find("a", class_="name")
        if not author_tag:
            print("No author name found in part:", part)
            continue
        author = Author(name=author_tag.text.strip())
        title_tag = soup.find("a", class_="title")
        if title_tag:
            author.title = title_tag.text.strip()
        image_tag = soup.find("img")
        src = image_tag.get("src") if isinstance(image_tag, Tag) else None
        if isinstance(src, str):
            author.image = src
        authors.append(author)
    return authors


def markdownify(text: str) -> str:
    """
    Converts markdown text to HTML string
    """
    from markdown import markdown

    return str(markdown(text))
