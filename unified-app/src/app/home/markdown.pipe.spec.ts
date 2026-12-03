import { TestBed } from '@angular/core/testing';
import { DomSanitizer } from '@angular/platform-browser';
import { MarkdownPipe } from '../pipes/markdown.pipe';

describe('MarkdownPipe', () => {
  let pipe: MarkdownPipe;

  beforeEach(async () => {
    await TestBed.configureTestingModule({
      imports: [MarkdownPipe],
    }).compileComponents();

    const sanitizer = TestBed.inject(DomSanitizer);
    pipe = new MarkdownPipe(sanitizer);
  });

  function html(input: string): string {
    const result = pipe.transform(input);
    // DomSanitizer.bypassSecurityTrustHtml wraps the string;
    // access the internal value via the well-known property name.
    return (result as any).changingThisBreaksApplicationSecurity ?? String(result);
  }

  it('returns a string (not null or undefined)', () => {
    const result = pipe.transform('hello');
    expect(result).not.toBeNull();
    expect(result).not.toBeUndefined();
  });

  it('returns empty string for empty input', () => {
    const result = pipe.transform('');
    expect(result).toBe('');
  });

  it('returns empty string for undefined input', () => {
    const result = pipe.transform(undefined);
    expect(result).toBe('');
  });

  it('converts **text** to <strong>text</strong>', () => {
    const out = html('**bold**');
    expect(out).toContain('<strong>bold</strong>');
  });

  it('converts *text* to <em>text</em>', () => {
    const out = html('*italic*');
    expect(out).toContain('<em>italic</em>');
  });

  it('wraps output in a paragraph tag', () => {
    const out = html('hello');
    expect(out).toMatch(/^<p>/);
  });

  it('converts double newline to paragraph break', () => {
    const out = html('line one\n\nline two');
    expect(out).toContain('</p><p>');
  });

  it('converts single newline to <br>', () => {
    const out = html('line one\nline two');
    expect(out).toContain('<br>');
  });

  it('passes through plain text unchanged inside the paragraph wrapper', () => {
    const out = html('just text');
    expect(out).toContain('just text');
  });

  describe('safe markdown elements', () => {
    it('preserves headings h1 through h4', () => {
      const out = html('# H1\n## H2\n### H3\n#### H4');
      expect(out).toContain('<h1>H1</h1>');
      expect(out).toContain('<h2>H2</h2>');
      expect(out).toContain('<h3>H3</h3>');
      expect(out).toContain('<h4>H4</h4>');
    });

    it('preserves unordered and ordered lists', () => {
      const out = html('- item a\n- item b\n\n1. first\n2. second');
      expect(out).toContain('<ul>');
      expect(out).toContain('<ol>');
      expect(out).toContain('<li>item a</li>');
      expect(out).toContain('<li>first</li>');
    });

    it('preserves markdown tables', () => {
      const out = html('| Name | Value |\n| --- | --- |\n| A | 1 |');
      expect(out).toContain('<table>');
      expect(out).toContain('<thead>');
      expect(out).toContain('<tbody>');
      expect(out).toContain('<tr>');
      expect(out).toContain('<th>Name</th>');
      expect(out).toContain('<td>A</td>');
    });

    it('preserves blockquotes, horizontal rules, inline code, code blocks, and https links', () => {
      const out = html(
        '> quoted text\n\n---\n\nUse `foo()` or:\n\n```ts\nconst x = 1;\n```\n\n[docs](https://example.com)'
      );
      expect(out).toContain('<blockquote>');
      expect(out).toContain('<hr>');
      expect(out).toContain('<code>foo()</code>');
      expect(out).toContain('<pre>');
      expect(out).toContain('<a href="https://example.com">docs</a>');
    });
  });

  describe('XSS sanitization', () => {
    it('strips <script> tags', () => {
      const out = html('Hello <script>alert(1)</script> world');
      expect(out).not.toContain('<script');
      expect(out).not.toContain('alert(1)');
      expect(out).toContain('Hello');
      expect(out).toContain('world');
    });

    it('strips inline event handlers like onerror on <img>', () => {
      const out = html('<img src=x onerror=alert(1)>');
      expect(out).not.toContain('onerror');
      expect(out).not.toContain('alert(1)');
    });

    it('neutralizes javascript: URLs in markdown links', () => {
      const out = html('[click](javascript:alert(1))');
      expect(out).not.toContain('href="javascript:');
      expect(out).not.toContain("href='javascript:");
    });
  });
});
