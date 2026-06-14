import xml.etree.ElementTree as ET
import json
import re
import os

INPUT_FILE = "export_1.xml"   # change this to your actual filename
OUTPUT_FILE = "onepiece_data.json"

# ─── Clean wiki markup ─────────────────────────────────────────────────────

def clean_wiki_text(text):
    # Remove templates {{...}}
    while '{{' in text:
        start = text.find('{{')
        depth = 0
        end = start
        for i in range(start, len(text)):
            if text[i:i+2] == '{{':
                depth += 1
                i += 1
            elif text[i:i+2] == '}}':
                depth -= 1
                if depth == 0:
                    end = i + 2
                    break
        text = text[:start] + ' ' + text[end:]

    # Remove [[File:...]] and [[Image:...]]
    text = re.sub(r'\[\[(?:File|Image):[^\]]*\]\]', '', text)

    # Convert [[link|display]] to display text
    text = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]+)\]\]', r'\1', text)

    # Remove [http... links]
    text = re.sub(r'\[https?://[^\s\]]+(?:\s([^\]]+))?\]', r'\1', text)

    # Remove HTML tags
    text = re.sub(r'<[^>]+>', '', text)

    # Remove === headings === but keep the text
    text = re.sub(r'={2,}(.+?)={2,}', r'\n\n\1\n\n', text)

    # Remove bold/italic markup
    text = re.sub(r"'{2,}", '', text)

    # Remove table markup
    text = re.sub(r'^\s*[|!].*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\|-.*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*\{[|].*$', '', text, flags=re.MULTILINE)
    text = re.sub(r'^\s*[|]\}.*$', '', text, flags=re.MULTILINE)

    # Remove category links
    text = re.sub(r'\[\[Category:[^\]]*\]\]', '', text)

    # Remove ref tags
    text = re.sub(r'<ref[^>]*>.*?</ref>', '', text, flags=re.DOTALL)
    text = re.sub(r'<ref[^>]*/>', '', text)

    # Clean up excessive whitespace
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r'[ \t]+', ' ', text)

    return text.strip()

# ─── Chunk text ────────────────────────────────────────────────────────────

def chunk_text(title, text, chunk_size=400, overlap=50):
    paragraphs = [p.strip() for p in text.split('\n\n') if p.strip()]
    chunks = []
    current_section = title
    buffer = []
    buffer_words = 0

    for para in paragraphs:
        # Detect section headers (short lines)
        if len(para.split()) <= 8 and not para.endswith('.'):
            if buffer:
                chunk = f"{current_section}: {' '.join(buffer)}"
                if len(chunk.split()) > 15:
                    chunks.append(chunk)
                buffer = []
                buffer_words = 0
            current_section = f"{title} - {para.strip()}"
            continue

        words = para.split()
        buffer.extend(words)
        buffer_words += len(words)

        if buffer_words >= chunk_size:
            chunk = f"{current_section}: {' '.join(buffer[:chunk_size])}"
            chunks.append(chunk)
            buffer = buffer[chunk_size - overlap:]
            buffer_words = len(buffer)

    if buffer:
        chunk = f"{current_section}: {' '.join(buffer)}"
        if len(chunk.split()) > 15:
            chunks.append(chunk)

    return chunks

# ─── Parse XML ─────────────────────────────────────────────────────────────

def parse_xml(filename):
    print(f"Parsing {filename}...")

    # Handle large files
    tree = ET.parse(filename)
    root = tree.getroot()

    # MediaWiki XML namespace
    ns = {'mw': 'http://www.mediawiki.org/xml/export-0.11/'}

    all_chunks = []
    page_count = 0
    skipped = 0

    for page in root.findall('mw:page', ns):
        title_el = page.find('mw:title', ns)
        text_el = page.find('.//mw:text', ns)

        if title_el is None or text_el is None:
            skipped += 1
            continue

        title = title_el.text.strip()
        raw_text = text_el.text or ""

        # Skip non-content pages
        if any(title.startswith(prefix) for prefix in [
            'Template:', 'Category:', 'File:', 'User:',
            'Talk:', 'Help:', 'MediaWiki:', 'Special:'
        ]):
            skipped += 1
            continue

        # Skip redirect pages
        if raw_text.strip().startswith('#REDIRECT') or \
           raw_text.strip().startswith('#redirect'):
            skipped += 1
            continue

        # Clean and chunk
        clean_text = clean_wiki_text(raw_text)

        if len(clean_text.split()) < 30:
            skipped += 1
            continue

        chunks = chunk_text(title, clean_text)

        for j, chunk in enumerate(chunks):
            all_chunks.append({
                "id": f"{title}_{j}",
                "text": chunk,
                "source": title
            })

        page_count += 1
        print(f"  [{page_count}] {title} → {len(chunks)} chunks")

    return all_chunks, page_count, skipped

# ─── Main ──────────────────────────────────────────────────────────────────

def main():
    # Find all XML files in folder
    xml_files = [f for f in os.listdir('.') if f.endswith('.xml')]

    if not xml_files:
        print("No XML files found in current folder!")
        return

    print(f"Found XML files: {xml_files}\n")

    all_chunks = []

    for xml_file in xml_files:
        chunks, pages, skipped = parse_xml(xml_file)
        all_chunks.extend(chunks)
        print(f"\n✓ {xml_file}: {pages} pages, "
              f"{skipped} skipped, {len(chunks)} chunks\n")

    # Save
    with open(OUTPUT_FILE, 'w', encoding='utf-8') as f:
        json.dump(all_chunks, f, ensure_ascii=False, indent=2)

    print(f"\n🏴‍☠️ DONE!")
    print(f"Total chunks : {len(all_chunks)}")
    print(f"Saved to     : {OUTPUT_FILE}")

if __name__ == "__main__":
    main()