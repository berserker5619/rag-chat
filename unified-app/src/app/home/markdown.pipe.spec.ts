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
});
