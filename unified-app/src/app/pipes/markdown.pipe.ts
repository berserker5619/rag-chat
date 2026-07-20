import { Pipe, PipeTransform } from '@angular/core';
import { marked } from 'marked';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';

@Pipe({ name: 'markdown', standalone: true })
export class MarkdownPipe implements PipeTransform {
  constructor(private sanitizer: DomSanitizer) {}

  transform(value: string | undefined | null): SafeHtml {
    if (!value) return '';
    const raw  = marked.parse(value, { breaks: true }) as string;
    const html = raw.replace(/<\/p>\n<p>/g, '</p><p>');
    return this.sanitizer.bypassSecurityTrustHtml(html);
  }
}
