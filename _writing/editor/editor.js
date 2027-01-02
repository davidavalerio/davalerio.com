// The essay editor's page (editor.mjs serves it): the list of essay notes, and one note set as the
// site sets it and edited in place. A note's body arrives as blocks, each with its own markdown; a
// block that is not touched goes back into the note exactly as it was, and only an edited one is
// written out again, so the note in Obsidian changes where the page was changed and nowhere else.

const $ = (s, r = document) => r.querySelector(s);
const el = (tag, props = {}, ...kids) => {
    const e = Object.assign(document.createElement(tag), props);
    e.append(...kids);
    return e;
};
const bar = $('#bar'), main = $('#main'), noteBox = $('#note');

async function api(path, data, keepalive = false) {
    const r = await fetch(path, data ? {
        method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Editor': '1' }, body: JSON.stringify(data), keepalive,
    } : { cache: 'no-store' });
    const j = await r.json().catch(() => ({}));
    if (!r.ok) throw Object.assign(new Error(j.error || 'The mini did not answer'), { status: r.status, data: j });
    return j;
}

// A message under the bar, with any buttons or links it carries; say() alone clears it
function say(text, ...extras) {
    noteBox.hidden = !text;
    noteBox.replaceChildren(text || '', ...extras);
}

const act = (label, fn) => el('button', { type: 'button', textContent: label, onclick: fn });

// --- The three essay lists ---

const shelves = { Drafts: '/', Ideas: '/ideas/', Published: '/published/' };
const shelfOf = n => n.status === 'published' ? 'Published' : n.status === 'draft' ? 'Drafts' : 'Ideas';

async function shelf() {
    const pages = Object.entries(shelves);
    const [title] = pages.find(([, href]) => href === path || href === path + '/');
    document.title = title + ' | Essays';
    const nav = el('nav', {}, ...pages.map(([label, href]) => {
        const link = el('a', { href, textContent: label });
        if (label === title) link.setAttribute('aria-current', 'page');
        return link;
    }));
    bar.replaceChildren(el('h1', { className: 'name', textContent: 'Essays' }), nav);

    const notes = await api('/api/notes');
    const items = notes.filter(n => shelfOf(n) === title);
    items.sort((a, b) => (title === 'Published' && b.date.localeCompare(a.date)) || a.title.localeCompare(b.title));
    const box = el('div', { className: 'shelf' });
    const list = el('ul');
    const empty = () => box.replaceChildren(el('p', {
        textContent: title === 'Published' ? 'Nothing published yet.' : `No ${title.toLowerCase()} yet.`,
    }));
    box.append(list);
    for (const n of items) {
        const row = el('li', {}, el('div', {},
            el('a', { href: '/e/' + encodeURIComponent(n.name), textContent: n.title }),
            n.subtitle ? el('span', { textContent: n.subtitle }) : ''));
        if (title === 'Published') row.append(el('time', { textContent: n.date }));
        if (n.trashHash) {
            const button = act('Delete', async () => {
                if (!confirm(`Delete “${n.title}”?\n\nThis moves the Strata note “${n.name}” to the Trash on the mini.`)) return;
                button.disabled = true;
                try {
                    await api('/api/trash', { name: n.name, hash: n.trashHash });
                    row.remove();
                    if (!list.childElementCount) empty();
                } catch (e) {
                    button.disabled = false;
                    alert(e.message);
                }
            });
            button.setAttribute('aria-label', 'Delete ' + n.title);
            row.append(button);
        }
        list.append(row);
    }
    if (!items.length) empty();
    main.replaceChildren(box);
}

// --- Markdown from the page ---

const BLOCKS = new Set(['P', 'DIV', 'H1', 'H2', 'H3', 'H4', 'H5', 'H6', 'BLOCKQUOTE', 'UL', 'OL', 'HR', 'PRE']);
const KNOWN = new Set([...BLOCKS, 'LI', 'STRONG', 'B', 'EM', 'I', 'A', 'CODE', 'BR', 'DEL', 'S']);
const LETTER = /[\p{L}\p{N}]/u;

// Whether a block is one the editor can write back as markdown; anything else is shown and left alone
function simple(node) {
    if (!BLOCKS.has(node.tagName) || node.tagName === 'DIV') return false;
    for (const e of [node, ...node.querySelectorAll('*')]) {
        if (!KNOWN.has(e.tagName) || e.tagName === 'DIV') return false;
        for (const a of e.attributes) {
            const fine = (e.tagName === 'A' && (a.name === 'href' || (a.name === 'class' && /^(uri|email)$/.test(a.value))))
                || (e.tagName === 'OL' && (a.name === 'start' || (a.name === 'type' && a.value === '1')))
                || (/^H[1-6]$/.test(e.tagName) && a.name === 'id' && /^[\w-]+$/.test(a.value));
            if (!fine) return false;
        }
    }
    return true;
}

function esc(text) {
    return text.replace(/\\/g, '\\\\').replace(/([*`])/g, '\\$1')
        .replace(/_/g, (m, i, s) => LETTER.test(s[i - 1] || '') && LETTER.test(s[i + 1] || '') ? '_' : '\\_')
        .replace(/<(?=[a-zA-Z/!?])/g, '\\<').replace(/&(?=#?\w+;)/g, '\\&')
        .replace(/\[(?=[^\]]*\]\()/g, '\\[').replace(/~~/g, '\\~~');
}

// markers go inside any space at the ends, where markdown needs them
function wrap(s, mark) {
    const m = /^(\s*)([\s\S]*?)(\s*)$/.exec(s);
    return m[2] ? m[1] + mark + m[2] + mark + m[3] : m[1] + m[3];
}

function code(text) {
    const ticks = '`'.repeat(Math.max(0, ...(text.match(/`+/g) || []).map(t => t.length)) + 1);
    const pad = /^`|`$/.test(text) ? ' ' : '';
    return ticks + pad + text + pad + ticks;
}

function inline(node) {
    let out = '';
    for (const c of node.childNodes) {
        if (c.nodeType === 3) out += esc(c.data.replace(/[ \t\r\n]+/g, ' '));
        if (c.nodeType !== 1) continue;
        const t = c.tagName, href = c.getAttribute('href');
        if (t === 'BR') out += '\n';
        else if (t === 'STRONG') out += wrap(inline(c), '**');
        else if (t === 'EM') out += wrap(inline(c), '*');
        else if (t === 'DEL') out += wrap(inline(c), '~~');
        else if (t === 'CODE') out += code(c.textContent);
        else if (t === 'A' && href) {
            if (c.textContent === href && /^(https?:|mailto:)\S+$/.test(href)) out += `<${href}>`;
            else out += `[${inline(c).replace(/\n/g, ' ').replace(/(?<!\\)([[\]])/g, '\\$1')}](${/[\s()<>]/.test(href) ? `<${href}>` : href})`;
        } else out += inline(c);
    }
    return out;
}

// A paragraph's text, with anything at the start of a line that markdown would read as a mark escaped
function para(node) {
    return inline(node).replace(/ *\n */g, '\n').trim().split('\n').map(line =>
        /^(#{1,6}(\s|$)|>|[-+](\s|$)|=+\s*$|-{2,}\s*$|:::|~~~|\|)/.test(line) ? '\\' + line : line.replace(/^(\d+)([.)])(?=\s|$)/, '$1\\$2')).join('\n');
}

// The blocks inside a quote or a list item; text lying loose among them is gathered into paragraphs
function inner(node) {
    const out = [];
    let run = el('p');
    const flush = () => {
        const s = para(run);
        if (s) out.push(s);
        run = el('p');
    };
    for (const c of [...node.childNodes]) {
        if (c.nodeType === 1 && BLOCKS.has(c.tagName)) {
            flush();
            const s = block(c);
            if (s) out.push(s);
        } else run.append(c);
    }
    flush();
    return out;
}

function list(node) {
    const items = [...node.children].filter(c => c.tagName === 'LI');
    const loose = items.some(li => li.querySelector(':scope > p'));
    let n = +node.getAttribute('start') || 1;
    return items.map(li => {
        const mark = node.tagName === 'OL' ? `${n++}. ` : '- ';
        return mark + inner(li).join(loose ? '\n\n' : '\n').split('\n').map((l, i) => i && l ? ' '.repeat(mark.length) + l : l).join('\n');
    }).join(loose ? '\n\n' : '\n');
}

function block(node) {
    const t = node.tagName;
    if (/^H[1-6]$/.test(t)) {
        const s = para(node).replace(/\n+/g, ' ');
        return s ? '#'.repeat(+t[1]) + ' ' + s + (node.id ? ` {#${node.id}}` : '') : '';
    }
    if (t === 'HR') return '---';
    if (t === 'PRE') {
        const text = node.textContent.replace(/\n$/, '');
        const fence = '`'.repeat(Math.max(2, ...(text.match(/`+/g) || []).map(x => x.length)) + 1);
        return `${fence}\n${text}\n${fence}`;
    }
    if (t === 'BLOCKQUOTE') return inner(node).join('\n\n').split('\n').map(l => l ? '> ' + l : '>').join('\n');
    if (t === 'UL' || t === 'OL') return list(node);
    return para(node);
}

// A copy of a block with the browser's own markup settled into the few tags markdown has
function tidy(root) {
    for (const e of [...root.querySelectorAll('span, font, u')]) e.replaceWith(...e.childNodes);
    for (const e of [...root.querySelectorAll('b, i, s, strike')]) {
        const n = el({ B: 'strong', I: 'em' }[e.tagName] || 'del');
        n.append(...e.childNodes);
        e.replaceWith(n);
    }
    for (const e of [...root.querySelectorAll('strong strong, em em, del del')]) e.replaceWith(...e.childNodes);
    root.normalize();
    for (const e of [...root.querySelectorAll('strong, em, del')]) {
        while (e.parentNode && e.nextSibling && e.nextSibling.nodeType === 1 && e.nextSibling.tagName === e.tagName) {
            e.append(...e.nextSibling.childNodes);
            e.nextSibling.remove();
        }
    }
    root.normalize();
    return root;
}

// --- One note ---

async function edit(name) {
    let note, body, h1, sub, meta, state, go, tools;
    let dirty = false, saving = false, again = false, busy = false, clash = false, retitled = false, timer = 0, saved = 'Saved';

    let uploading = false, file = '';
    const picker = el('input', { type: 'file', hidden: true, accept: 'image/jpeg,image/png,image/webp,image/heic,image/heif,image/avif' });
    const preview = el('img');
    const alt = el('input', { type: 'text', placeholder: 'Alt Text (Optional)', ariaLabel: 'Alt Text', oninput: () => {
        preview.alt = alt.value;
        changed();
    } });
    const choose = act('Add Picture', () => picker.click());
    const remove = act('Remove', () => {
        if (busy || uploading) return;
        displayPicture({});
        changed();
    });
    const hint = el('span', { textContent: 'or drop one here' });
    const picture = el('figure', { className: 'feature picture' }, picker, preview,
        el('div', {}, choose, hint, remove), alt);

    function displayPicture(p) {
        file = p.file || '';
        preview.hidden = remove.hidden = alt.hidden = !file;
        hint.hidden = !!file;
        alt.value = preview.alt = p.alt || '';
        if (file) preview.src = '/api/picture/' + file;
        else preview.removeAttribute('src');
        choose.textContent = file ? 'Replace Picture' : 'Add Picture';
    }

    async function attach(image) {
        if (!image || !note || uploading || busy || clash) return;
        if (image.size > 32 * 1024 ** 2) return say('Choose a picture under 32 MB.');
        uploading = go.disabled = choose.disabled = remove.disabled = true;
        const label = choose.textContent;
        choose.textContent = 'Preparing Picture…';
        try {
            const response = await fetch('/api/picture', { method: 'POST', headers: { 'X-Editor': '1' }, body: image });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error);
            displayPicture(result);
            changed();
            await save();
        } catch (e) {
            choose.textContent = label;
            say(e.message);
        } finally {
            uploading = go.disabled = choose.disabled = remove.disabled = false;
        }
    }
    picker.onchange = () => {
        attach(picker.files[0]);
        picker.value = '';
    };
    picture.ondragover = e => {
        e.preventDefault();
        picture.classList.add('over');
    };
    picture.ondragleave = e => {
        if (!picture.contains(e.relatedTarget)) picture.classList.remove('over');
    };
    picture.ondrop = e => {
        e.preventDefault();
        picture.classList.remove('over');
        attach(e.dataTransfer.files[0]);
    };
    window.addEventListener('dragover', e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });
    window.addEventListener('drop', e => { if (e.dataTransfer.types.includes('Files')) e.preventDefault(); });

    const build = n => {
        const tpl = el('template');
        tpl.innerHTML = n.html;
        const kids = [...tpl.content.childNodes].filter(c => c.nodeType === 1 || (c.nodeType === 3 && c.data.trim()));
        if (!n.lock && kids.length === 1 && kids[0].nodeType === 1 && simple(kids[0])) return kids[0];
        const box = el('div', { className: 'locked', contentEditable: 'false', title: 'This part is edited in Obsidian' });
        box.append(tpl.content);
        if (n.off || box.querySelector('img[src^="http"]:not([src^="https://davalerio.com/"])')) {
            box.classList.add('elsewhere');
            box.title = 'The published page leaves this out';
        }
        return box;
    };

    const show = n => {
        note = n;
        document.title = n.title;
        h1.textContent = n.title;
        sub.textContent = n.subtitle;
        displayPicture(n.picture);
        body.replaceChildren();
        let prev = null;
        n.blocks.forEach((b, i) => {
            const node = build(b);
            body.append(node);
            Object.assign(node, { _src: b.src, _sep: i ? b.sep : n.head, _prev: prev, _html: node.outerHTML });
            prev = node;
        });
        if (![...body.children].some(c => !c.classList.contains('locked'))) body.append(el('p', {}, el('br')));
        dirty = false;
        saved = 'Saved';
        status();
    };

    const status = () => {
        const section = shelfOf(note);
        back.href = shelves[section];
        back.textContent = '← ' + section;
        const published = note.status === 'published';
        const kind = { paper: 'Paper', conversation: 'Conversation' }[note.kind] || 'Essay';
        meta.textContent = `${kind}, ${published ? note.date : note.status === 'draft' ? 'Draft' : 'Idea'}`;
        state.textContent = [saved, published ? (note.live === 'live' && !dirty ? 'Live' : 'Changes Not Live') : ''].filter(Boolean).join(', ');
        if (!busy && !go.armed) go.textContent = published ? 'Update' : 'Publish';
    };

    // The note's body as the page now stands, and what each block is to remember once it is saved
    const collect = () => {
        let out = '', prev = null;
        const binds = [];
        for (let node of [...body.childNodes]) {
            if (node.nodeType === 3 && node.data.trim()) {
                const p = el('p');
                node.replaceWith(p);
                p.append(node);
                node = p;
            }
            if (node.nodeType !== 1) continue;
            const html = node.outerHTML;
            const kept = node._src != null && (node._html === html || node.classList.contains('locked'));
            const src = kept ? node._src : node.classList.contains('locked') ? '' : block(tidy(node.cloneNode(true)));
            if (!src) continue;
            const sep = node._src != null && node._prev === prev ? node._sep : prev ? '\n\n' : '';
            binds.push([node, { _src: src, _sep: sep, _prev: prev, _html: html }]);
            out += sep + src;
            prev = node;
        }
        return { body: prev ? out + (note.blocks.length ? note.tail : '\n') : '', binds };
    };

    const save = async (force = false, leaving = false) => {
        clearTimeout(timer);
        if (saving) return void (again = true);
        if ((!dirty && !force) || (clash && !force)) return;
        saving = true;
        dirty = false;
        saved = 'Saving…';
        status();
        const out = collect();
        // a new title renames the note's file once the title is left, not at every pause in typing it
        const rename = retitled && (leaving || document.activeElement !== h1);
        try {
            const r = await api('/api/save', {
                name: note.name, hash: note.hash, title: h1.textContent.replace(/\s+/g, ' ').trim(),
                subtitle: sub.textContent.replace(/\s+/g, ' ').trim(), body: out.body, force, rename, picture: { file, alt: alt.value },
            }, leaving && new Blob([out.body]).size < 50000);
            if (rename) retitled = false;
            for (const [node, keep] of out.binds) Object.assign(node, keep);
            if (r.name !== note.name) history.replaceState(null, '', '/e/' + encodeURIComponent(r.name));
            Object.assign(note, r, { blocks: out.binds, tail: out.binds.length && !note.blocks.length ? '\n' : note.tail });
            document.title = h1.textContent.trim() || note.title;
            saved = 'Saved';
            if (clash) say();
            clash = false;
        } catch (e) {
            dirty = true;
            saved = 'Not Saved';
            if (e.status === 409) {
                clash = true;
                say('This note changed in Obsidian while it was being edited here.', act('Keep This Version', () => save(true)), act('Load the Obsidian Version', () => reload()));
            } else say(`Not saved: ${e.message}`, act('Try Again', () => save()));
        }
        saving = false;
        status();
        if (again) {
            again = false;
            changed();
        }
    };

    // The browser sets a new list inside the paragraph it came from; markdown has it stand beside
    const settle = () => {
        const s = getSelection();
        const keep = s.rangeCount ? [s.anchorNode, s.anchorOffset, s.focusNode, s.focusOffset] : null;
        for (const p of [...body.children]) {
            if (p.classList.contains('locked') || !/^(P|DIV)$/.test(p.tagName) || ![...p.children].some(c => BLOCKS.has(c.tagName))) continue;
            const out = [];
            let run = null;
            for (const c of [...p.childNodes]) {
                if (c.nodeType === 1 && BLOCKS.has(c.tagName)) {
                    run = null;
                    out.push(c);
                } else if (c.nodeType === 1 || c.data.trim()) {
                    if (!run) out.push(run = el('p'));
                    run.append(c);
                }
            }
            p.replaceWith(...out);
            if (keep && keep[0].isConnected && keep[2].isConnected) s.setBaseAndExtent(...keep);
        }
        if (!body.firstChild) body.append(el('p', {}, el('br')));
    };

    // Everything typed so far, saved: waits out a save under way, then saves what came after it
    const flush = async () => {
        for (let i = 0; i < 100 && saving; i++) await new Promise(ok => setTimeout(ok, 50));
        again = false;
        if (dirty && !clash) await save();
        return !dirty && !saving;
    };

    const changed = () => {
        settle();
        dirty = true;
        saved = 'Saving…';
        status();
        clearTimeout(timer);
        timer = setTimeout(save, 800);
    };

    const reload = async quiet => {
        const y = scrollY;
        try {
            const fresh = await api('/api/note?name=' + encodeURIComponent(note.name));
            if (quiet && (dirty || saving || uploading || busy)) return;
            show(fresh);
            clash = false;
            say();
            scrollTo(0, y);
        } catch (e) {
            say(e.message, el('a', { href: '/', textContent: 'All Essays' }));
        }
    };

    // --- The page ---

    const anchor = () => {
        const s = getSelection();
        if (!s.rangeCount || !body.contains(s.anchorNode)) return null;
        return s.anchorNode.nodeType === 1 ? s.anchorNode : s.anchorNode.parentElement;
    };
    const top = node => {
        while (node && node.parentNode !== body) node = node.parentNode;
        return node;
    };
    const cmd = (name, value) => {
        body.focus();
        document.execCommand(name, false, value);
        changed();
    };
    const heading = n => {
        const a = anchor();
        if (a) cmd('formatBlock', a.closest(`h${n}`) ? 'p' : `h${n}`);
    };

    const quote = () => {
        const s = getSelection();
        if (!anchor()) return;
        const r = s.getRangeAt(0), keep = [r.startContainer, r.startOffset, r.endContainer, r.endOffset];
        const first = top(r.startContainer), last = top(r.endContainer);
        if (!first || !last) return;
        const run = [];
        for (let n = first; n; n = n === last ? null : n.nextElementSibling) run.push(n);
        if (first.tagName === 'BLOCKQUOTE') {
            for (const q of run.filter(n => n.tagName === 'BLOCKQUOTE')) {
                if (![...q.children].some(c => BLOCKS.has(c.tagName))) {
                    const p = el('p');
                    p.append(...q.childNodes);
                    q.append(p);
                }
                q.replaceWith(...q.childNodes);
            }
        } else {
            const q = el('blockquote');
            first.before(q);
            for (const n of run) {
                if (n.classList.contains('locked')) break;
                q.append(n);
            }
            if (!q.firstChild) q.remove();
        }
        s.setBaseAndExtent(...keep);
        changed();
    };

    const link = () => {
        const s = getSelection();
        if (!anchor()) return;
        const range = s.getRangeAt(0).cloneRange();
        const a = anchor().closest('a');
        const input = el('input', { type: 'text', inputMode: 'url', placeholder: 'Paste or type a link', value: a ? a.getAttribute('href') : '' });
        const close = apply => {
            box.remove();
            tools.hidden = false;
            body.focus();
            s.removeAllRanges();
            s.addRange(range);
            if (!apply) return;
            let href = input.value.trim();
            if (href && !/^[a-z][a-z0-9+.-]*:|^[/#]/i.test(href)) href = 'https://' + href;
            if (a && href) a.setAttribute('href', href);
            else if (a) {
                s.selectAllChildren(a);
                document.execCommand('unlink');
            } else if (href && range.collapsed) {
                const text = el('a', { textContent: href });
                text.setAttribute('href', href);
                document.execCommand('insertHTML', false, text.outerHTML);
            } else if (href) document.execCommand('createLink', false, href);
            changed();
        };
        const box = el('div', { className: 'tools' }, input, act('Apply', () => close(true)), act('Cancel', () => close(false)));
        input.onkeydown = e => {
            if (e.key === 'Enter' || e.key === 'Escape') {
                e.preventDefault();
                close(e.key === 'Enter');
            }
        };
        tools.hidden = true;
        tools.after(box);
        input.focus();
        input.select();
    };

    const publish = async () => {
        if (clash) return;
        if (!go.armed) {
            go.armed = setTimeout(() => {
                go.armed = 0;
                status();
            }, 6000);
            go.textContent = note.status === 'published' ? 'Confirm Update' : 'Confirm Publish';
            return;
        }
        clearTimeout(go.armed);
        go.armed = 0;
        busy = true;
        go.disabled = true;
        go.textContent = 'Publishing…';
        const was = note.status === 'published';
        try {
            if (!await flush()) throw new Error('The latest changes are not saved yet; try again in a moment');
            Object.assign(note, await api('/api/publish', { name: note.name, hash: note.hash }));
            say(`${was ? 'Updated' : 'Published'}. The live page shows it in about a minute.`, el('a', { href: note.url, target: '_blank', textContent: ' View Live Page' }));
        } catch (e) {
            if (e.status === 409) await reload();
            say(e.status === 409 ? 'This note changed in Obsidian, so it was loaded again. Nothing was published.' : e.message);
        }
        busy = false;
        go.disabled = false;
        status();
    };

    const TOOLS = [
        ['B', 'b', 'Bold', () => cmd('bold'), a => a.closest('strong, b')],
        ['I', 'i', 'Italic', () => cmd('italic'), a => a.closest('em, i')],
        ['Link', '', 'Link', link, a => a.closest('a')],
        ['Heading', '', 'Heading', () => heading(2), a => a.closest('h2')],
        ['Subheading', '', 'Subheading', () => heading(3), a => a.closest('h3')],
        ['Quote', '', 'Quote', quote, a => a.closest('blockquote')],
        ['List', '', 'List', () => cmd('insertUnorderedList'), a => a.closest('ul')],
        ['Numbered', '', 'Numbered List', () => cmd('insertOrderedList'), a => a.closest('ol')],
    ];
    tools = el('div', { className: 'tools' }, ...TOOLS.map(([label, cls, title, fn, on]) => {
        const b = el('button', { type: 'button', className: cls, textContent: label, title, onclick: fn });
        b.on = on;
        b.onpointerdown = b.onmousedown = e => e.preventDefault();
        return b;
    }));
    state = el('span');
    go = el('button', { type: 'button', className: 'go', onclick: publish });
    const back = el('a', { href: '/', textContent: '← Drafts' });
    back.onclick = async e => {
        if (uploading) return e.preventDefault();
        if (!dirty && !saving) return;
        e.preventDefault();
        if (await flush()) location.href = back.href;
    };
    bar.replaceChildren(back, tools, el('div', { className: 'side' }, state, go));
    window.addEventListener('beforeunload', e => {
        if (dirty || saving || uploading) e.preventDefault();
    });

    meta = el('p', { className: 'meta' });
    h1 = el('h1', { contentEditable: 'plaintext-only' });
    sub = el('p', { className: 'subtitle', contentEditable: 'plaintext-only' });
    h1.dataset.ph = 'Title';
    sub.dataset.ph = 'Subtitle';
    body = el('div', { className: 'body', contentEditable: 'true', spellcheck: true });
    main.replaceChildren(el('article', {}, el('header', { className: 'post' }, meta, h1, sub), picture, body));
    document.execCommand('defaultParagraphSeparator', false, 'p');

    h1.onblur = () => retitled && changed();
    for (const field of [h1, sub]) {
        field.oninput = () => {
            if (field === h1) retitled = true;
            changed();
        };
        field.onkeydown = e => {
            if (e.key === 'Enter') {
                e.preventDefault();
                (field === h1 ? sub : body).focus();
            }
        };
    }
    body.oninput = changed;
    body.onpaste = e => {
        e.preventDefault();
        document.execCommand('insertText', false, e.clipboardData.getData('text/plain'));
    };
    body.ondrop = e => e.preventDefault();
    body.onkeydown = e => {
        const mod = e.metaKey || e.ctrlKey;
        if (mod && e.key === 'k') {
            e.preventDefault();
            link();
        } else if (e.key === 'Enter' && !e.shiftKey) {
            // Return on an empty last line of a quote steps out of the quote
            const a = anchor(), p = a && a.closest('p');
            const q = p && p.parentNode;
            if (q && q.tagName === 'BLOCKQUOTE' && q.parentNode === body && !p.textContent.trim() && !p.nextElementSibling) {
                e.preventDefault();
                q.after(p);
                if (!q.firstChild) q.remove();
                getSelection().collapse(p, 0);
                changed();
            }
        }
    };
    document.addEventListener('keydown', e => {
        if ((e.metaKey || e.ctrlKey) && e.key === 's') {
            e.preventDefault();
            save();
        }
    });
    document.addEventListener('selectionchange', () => {
        const a = anchor();
        for (const b of tools.children) b.classList.toggle('on', !!(a && b.on(a)));
    });
    document.addEventListener('visibilitychange', () => {
        if (document.hidden && dirty) save(false, true);
    });

    try {
        show(await api('/api/note?name=' + encodeURIComponent(name)));
    } catch (e) {
        bar.replaceChildren(back);
        main.replaceChildren();
        return say(e.message);
    }

    // A change made in Obsidian shows here within a few seconds, unless this page has changes of its own to save
    setInterval(async () => {
        if (document.hidden || dirty || saving || uploading || busy || clash) return;
        try {
            const r = await api('/api/hash?name=' + encodeURIComponent(note.name));
            if (r.hash !== note.hash && !dirty && !saving) await reload(true);
        } catch (e) {
            if (e.status === 404) {
                clash = true;
                say('This note was renamed or removed.', el('a', { href: back.href, textContent: ' ' + shelfOf(note) }));
            }
        }
    }, 4000);
}

const path = decodeURIComponent(location.pathname);
(path.startsWith('/e/') ? edit(path.slice(3)) : shelf()).catch(e => say(e.message));
