import { Pipe, PipeTransform } from '@angular/core';
import { DomSanitizer, SafeHtml } from '@angular/platform-browser';

@Pipe({ name: 'markdown', standalone: true })
export class MarkdownPipe implements PipeTransform {
    constructor(private sanitizer: DomSanitizer) {}

    transform(text: string | undefined): SafeHtml {
        if (!text) return '';

        let html = text
            // Bold
            .replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>')
            // Italic
            .replace(/\*(.+?)\*/g, '<em>$1</em>')
            // Bullet lists (lines starting with - or *)
            .replace(/^[*-] (.+)$/gm, '<li>$1</li>')
            // Numbered lists
            .replace(/^\d+\. (.+)$/gm, '<li>$1</li>')
            // Wrap consecutive <li> in <ul>
            .replace(/(<li>[\s\S]*?<\/li>)(\n<li>[\s\S]*?<\/li>)*/g, '<ul>$&</ul>')
            // Double newline → paragraph break
            .replace(/\n\n+/g, '</p><p>')
            // Single newline → line break
            .replace(/\n/g, '<br>');

        return this.sanitizer.bypassSecurityTrustHtml(`<p>${html}</p>`);
    }
}
