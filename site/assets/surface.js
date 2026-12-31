/* Fixed teaching example. Never evaluate a graph or interpret a visitor's input as markup. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const one = sel => document.querySelector(sel);
  const all = sel => [...document.querySelectorAll(sel)];
  const make = (tag, text, classname) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (classname) node.className = classname;
    return node;
  };
  const home = !!$('landing');
  const scope = home ? '' : '../index.html';
  const catalog = window.titleWorkshop;
  const topics = window.workshopGuides || {};
  const editions = catalog.editions;
  const main = $('main');
  function lesson() {
    const field = $('title');
    const sample = field.defaultValue;
    const map = $('map');
    const explanations = {
      clean: ['Clean text', 'The pinned child Cycle removes whitespace from both ends. Require a title stops the Cycle when no characters remain.'],
      headline: ['Make headline', 'Convert the trimmed text to uppercase. One source character can turn into two letters. Try Straße.'],
      length: ['Count trimmed text', 'Count Unicode code points before converting to uppercase. For Straße the length is 6, even though STRASSE has 7 letters.']
    };
    function closeStep(restore) {
      const selected = one('[data-step][aria-expanded="true"]');
      if (selected) {
        selected.setAttribute('aria-expanded', 'false');
        if (restore) selected.focus();
      }
      $('stepInfo').hidden = true;
    }
    function state(mode) {
      // Python str.strip() also removes the four ASCII information separators.
      const raw = field.value;
      const space = /[\p{White_Space}\u001c-\u001f]/u;
      let start = 0;
      let end = raw.length;
      while (start < end && space.test(raw[start])) start++;
      while (end > start && space.test(raw[end - 1])) end--;
      const value = raw.slice(start, end);
      const length = Array.from(value).length;
      const upper = value.toUpperCase();
      const edited = mode === 'edited';
      const pass = value.length > 0 && !edited;
      const label = edited ? 'Input changed' : !pass ? 'Require a title failed' :
        mode === 'sample' ? 'Example output' : 'Completed in this page';
      map.dataset.state = edited ? mode : !pass ? 'failed' : mode;
      $('headline').textContent = pass ? upper : edited ? 'Ready' : 'Skipped';
      $('count').textContent = pass ? length + (length === 1 ? ' character' : ' characters') : edited ? 'Ready' : 'Skipped';
      $('resultLabel').textContent = label;
      $('result').textContent = edited ? 'Run the example to see the new result.' : !pass ?
        'No card created. Enter a title with at least one non-space character and run the example again.' :
        upper + ' · Source length ' + length;
      field.setAttribute('aria-invalid', String(!pass && !edited));
      field.setAttribute('aria-describedby', pass || edited ? 'scope' : 'result scope');
    }
    field.addEventListener('input', () => {
      if (map.dataset.state !== 'edited') state('edited');
    });
    $('lesson').addEventListener('submit', e => {
      e.preventDefault();
      state('completed');
      if (map.dataset.state === 'failed') field.focus();
    });
    one('[data-action="blank"]').onclick = () => {
      field.value = '';
      closeStep(false);
      state('failed');
      field.focus();
    };
    one('[data-action="reset"]').onclick = () => {
      field.value = sample;
      closeStep(false);
      state('sample');
      field.select();
    };
    all('[data-step]').forEach(node => {
      node.onclick = () => {
        const isOpen = node.getAttribute('aria-expanded') === 'true';
        closeStep(false);
        if (isOpen) return;
        const [title, text] = explanations[node.dataset.step];
        node.setAttribute('aria-expanded', 'true');
        one('#stepInfo h3').textContent = title;
        one('#stepInfo p').textContent = text;
        $('stepInfo').hidden = false;
        $('stepInfo').scrollIntoView({block:'nearest'});
      };
    });
    one('[data-action="hide-detail"]').onclick = () => closeStep(true);
    state('sample');
    window.addEventListener('pageshow', e => {
      if (e.persisted || field.value !== sample) state('edited');
    });
  }
  if (home) lesson();


  const read = $('reading');
  const article = $('article');
  const menu = one('.edition');
  const first = editions[0].version;
  const landings = new Set(['home', 'examples']);
  const current = () => {
    const [page, version, item] = location.hash.slice(1).split('/');
    return {page:page || (home ? 'home' : 'guide'), version:version || first, item};
  };
  const url = (page, version, item) => (landings.has(page) ? scope : '') + '#' + page + '/' + version + (item ? '/' + item : '');
  const commands = [
    ...catalog.actions.map(([name, text]) => ({id:'offline-' + name, title:name, text, group:'Offline runner'})),
    ...catalog.commands.map(cmd => ({
      id:'cli-' + cmd.name, title:cmd.name, text:cmd.title,
      info:cmd.required.length ? 'Required fields · ' + cmd.required.join(', ') : 'No required fields in this schema',
      group:'Studio CLI · ' + cmd.mode
    })),
    ...catalog.mcp.map(name => {
      const cmd = catalog.commands.find(x => 'studio_' + x.name === name);
      return {id:'mcp-' + name, title:name, text:cmd ? cmd.title : 'Use tools/list for the exact input schema.', group:'MCP server'};
    })
  ];
  for (const edition of editions) {
    const choice = make('option', edition.version + ' · build ' + edition.build);
    choice.value = edition.version;
    menu.append(choice);
  }
  function reference(item, version) {
    let section;
    let focus;
    let group = '';
    for (const command of commands) {
      const next = command.group.split(' · ')[0];
      if (group !== next) {
        group = next;
        section = make('div', undefined, 'reference');
        article.append(make('h2', group), section);
      }
      const row = make('div');
      if (item === command.id) {
        row.tabIndex = -1;
        row.className = 'chosen';
        focus = row;
      }
      const link = make('a', command.title);
      link.href = url('commands', version, command.id);
      const code = make('code');
      code.append(link);
      const description = make('div', command.text);
      if (command.info) description.append(make('small', command.group + ' · ' + command.info));
      row.append(code, description);
      section.append(row);
    }
    if (item && !focus) article.prepend(make('p','That entry is unavailable for this version. Check the reference below.', 'muted'));
    return focus;
  }
  // Cue times come from the reviewed edits. Captions below the picture
  // stay readable at narrow widths and when native controls cover the frame.
  const cues = {
    compare: [
      [0,"Find your saved workflows","Open Graphs in the top bar. Leave any draft in place."],
      [3,"Open Cycle Library","Find Cycle Library in Graphs."],
      [6,"Open the Store preview","The Store includes samples. You can also inspect your own files."],
      [10,"Inspect a private file","Use the private file option for packages outside the sample set."],
      [14,"Choose the first download","Select plant-labels-1.0.0.json. Studio checks the file on this Mac."],
      [18,"Check the source yourself","This lesson uses a fictional source. A file cannot prove who sent it."],
      [22,"Check what will run","Both steps work locally. No model, tool or connection is required."],
      [26,"Follow both paths","Seed and harvest use the same Cog. Check its version in both places."],
      [30,"Read both licenses","Open Licenses and release pins. Start with the Cycle."],
      [34,"Check the dependency","The formatting Cog has its own license and exact release pin."],
      [38,"Decide whether to trust it","Only accept the file if you trust its source and agree to both licenses."],
      [42,"Save version 1","Save to Graphs keeps a local copy. It starts no run."],
      [45,"A simulated reply goes missing","Choose Check saved copy before attempting another save."],
      [49,"Confirm the first copy","Studio found this exact version. It needs no second save."],
      [53,"Choose the second download","Select Choose another file, then plant-labels-2.0.0.json."],
      [57,"Check version 2","Check the source and version again before you compare the changes."],
      [61,"Compare with version 1","The Cog and its pin changed. Version 1 stays in Graphs."],
      [65,"Keep just version 1","Cancel the second save. The earlier copy and your draft stay in place."]
    ],
    tools: [
      [0,"Check access before a run","Open Run for the saved example. Nothing starts yet."],
      [4,"See who can use the files","Expand Tools by role. This example has three Agents and one Review."],
      [8,"Find the researcher","The task needs passages. A list of names cannot supply them."],
      [12,"Start with the originals","Select Review originals to jump to the file input."],
      [15,"Choose six sample folders","This recording uses a simulated picker and twelve sample files."],
      [19,"Leave Growth.md out of Plot 1","All 12 are available. Untick the first file to keep 11."],
      [22,"Confirm the 11 selected files","Allow file access for this setup. AI use needs separate approval."],
      [25,"Return to the same role","Back to role takes you to the researcher without closing Run."],
      [28,"Check the remaining gap","Names only means the researcher still cannot read a passage."],
      [32,"Find the missing tool","Choose Review reader to find the proposed change."],
      [35,"Check the proposal","Open Review reader fix. No change has been applied yet."],
      [38,"Compare the temporary fix","Apply to this run would leave the saved workflow unchanged."],
      [42,"Try Cancel first","Close the comparison. Your selection stays in Run."],
      [45,"Reopen Review reader fix","Select Save a new workflow version for future runs."],
      [49,"Keep the original too","Save version & use here adds a separate local version."],
      [52,"Check the saved result","Version 1.0.1 is in use. Saving gives no model permission."],
      [56,"Check the researcher again","The role now shows Read files and the eleven selected files."],
      [60,"Return to the old version","Undo last change switches this setup back to the original."],
      [63,"Confirm the old settings","Names only is back. The saved version stays in Graphs."],
      [66,"Check the limit before you leave","The limit is still 27. Close Run without starting any calls."]
    ],
    tour: [
      [0,"Follow one title","The two branches turn one input into a headline and a count."],
      [4.5,"Try a blank title","Choose “Try a blank title” to see what happens when the input is empty."],
      [8.8,"Read the check","The “Require a title” check stopped both branches. There is no card to use."],
      [13.6,"Correct the input","Type “Herb garden” in Working title."],
      [15.9,"Correct the input","The result stays empty while you edit."],
      [18.6,"Run the example","Choose Run example. You can also press Enter in the title field."],
      [23,"Read the card","The headline is HERB GARDEN. The original title has 11 characters, including the space."],
      [28.5,"See the steps","Choose “How it works” to follow the title through the Cycle."],
      [32.25,"Find the way back","Choose “Open the working example” to return to the same title."],
      [36.5,"Keep your result","The card is still here. Change the title and try again."]
    ],
    catalog: [
      [0,"One Cog, two labels","Choose Two garden labels in the Store preview."],
      [3.5,"Inspect the shared step","Open Clean a label. Both paths use it."],
      [6.6,"Check what it does","It trims spaces. Go back to Two garden labels."],
      [9.9,"Review the download","Check the version and any required access."],
      [13,"Keep the original file","Download the package. Leave the JSON unchanged."],
      [16.1,"Switch to Studio","Open Graphs in the top bar."],
      [18.4,"Find the library","Choose Cycle Library in Local graphs."],
      [20.7,"Use the offline examples","Choose Store preview in the library."],
      [23,"Match a download","Pick the package file to check its contents."],
      [25.5,"One byte changed","Studio refuses this copy. Choose the original instead."],
      [30,"The original matches","Check Two garden labels and version 1.0.0."],
      [33.2,"Read the license","Open License to see the terms for this version."],
      [36.6,"Review and save","Look at the two paths before saving the Cycle."],
      [39.2,"Confirm your choice","Check the box only if you agree to these terms."],
      [42.8,"Save to Graphs","This saves a local copy. The current graph stays intact."],
      [46.2,"Open the saved graph","Choose Open graph to see both uses of the Cog."],
      [49.3,"Try both paths","Choose Try safely to rehearse with sample text."],
      [52.3,"Rehearse with two labels","Enter Sage and Basil with spaces around each name."],
      [56.3,"Check both results","The spaces are gone. Press Escape to return to the graph."],
      [60.1,"Back on the canvas","Five steps, one shared Cog. Rehearsal saved no run."]
    ]
  };
  function addCaptions(page) {
    const movie = article.querySelector('video');
    const parts = page === 'compare' ? [0, 4, 8, 12, 14, 17] :
      page === 'tools' ? [0, 4, 8, 11, 13, 17] :
      page === 'catalog' ? [0, 5, 9, 11, 15, 18] : [0, 1, 3, 6, 7];
    if (!movie || !Object.prototype.hasOwnProperty.call(cues, page)) return;
    const steps = cues[page];
    const caption = make('div', undefined, 'sceneCue');
    const label = make('strong'), words = make('span');
    caption.append(label, words);
    movie.after(caption);
    let at = -1;
    const sync = () => {
      let i = steps.length - 1;
      while (i > 0 && steps[i][0] > movie.currentTime) i--;
      if (movie.error || i === at) return;
      at = i;
      label.textContent = steps[i][1];
      words.textContent = steps[i][2];
    };
    for (const event of ['timeupdate', 'seeked', 'loadedmetadata']) movie.addEventListener(event, sync);
    sync();
    const items = article.querySelectorAll(page === 'compare' ? '.plantTranscript ol > li' :
      page === 'tools' ? '.readerTranscript ol > li' :
      page === 'catalog' ? '.labelTranscript ol > li' : '#transcript + ol > li');
    items.forEach((row, i) => {
      const [seconds, title] = steps[parts[i]];
      const minute = Math.floor(seconds/60);
      const time = minute + ':' + String(Math.floor(seconds % 60)).padStart(2, '0');
      const button = make('button', '▶ ' + time, 'jumpTo');
      button.type = 'button';
      button.setAttribute('aria-label', 'Go to ' + time + ' · ' + title);
      button.addEventListener('click', () => {
        movie.pause();
        movie.currentTime = seconds;
        movie.focus({preventScroll:true});
        movie.scrollIntoView({block:'center'});
      });
      const heading = row.querySelector('strong:first-child');
      if (heading?.textContent.startsWith(time + ' · ')) heading.textContent = heading.textContent.slice(time.length + 3);
      row.prepend(button);
    });
    movie.addEventListener('error', () => {
      if (!movie.isConnected) return;
      caption.textContent = 'Video unavailable. Follow the written steps below.';
      for (const button of article.querySelectorAll('.jumpTo')) button.hidden = true;
    }, {once:true});
  }
  function render(moveFocus) {
    if ($('finder').open) $('finder').close();
    const {page, version, item} = current();
    const edition = editions.find(x => x.version === version);
    const start = home && landings.has(page) && !!edition;
    const entry = Object.prototype.hasOwnProperty.call(topics,page) && topics[page];
    const title = !edition ? 'Version unavailable' : start ? 'Build a workflow you can reuse' : entry ? entry.title : 'Guide unavailable';
    document.title = title + ' · Clauck' + (!start && edition ? ' ' + edition.version : '');
    if (home) $('landing').hidden = !start;
    read.hidden = start;
    menu.value = edition ? edition.version : '';
    article.querySelector('video')?.pause();
    article.replaceChildren();
    let target = main;
    if (start) {
      if (page === 'examples') target = $('title');
    } else {
      article.append(make('h1', title));
      if (!entry || !edition) {
        article.append(make('p', !edition ? 'Select a listed preview to see the example and reference for that build.' :
          'Use the guide index or search to find another page. Your example stays in this tab.'));
        const a = make('a','Open the guide index');
        a.href = url('guide', edition ? version : first);
        article.append(a);
      } else {
        article.append(make('p', entry.summary, 'lead'));
        // Only the reviewed static guide bodies shipped with the site are HTML.
        const content = document.createElement('template');
        content.innerHTML = entry.body;
        for (const part of content.content.querySelectorAll('[data-since],[data-before]')) {
          if (edition.build < Number(part.dataset.since) || edition.build >= Number(part.dataset.before)) part.remove();
        }
        article.append(content.content);
        addCaptions(page);
        for (const elem of all('[data-edition]')) elem.textContent = edition.version + ' · build ' + edition.build;
        for (const elem of all('[data-version]')) elem.textContent = edition.version;
        for (const elem of all('[data-hash]')) elem.textContent = edition[elem.dataset.hash];
        for (const elem of all('[data-release]')) elem.hidden = String(edition.build) !== elem.dataset.release;
        if (page === 'guide') {
          const index = make('div', undefined, 'index');
          for (const [slug, topic] of Object.entries(topics)) {
            if (slug === 'guide') continue;
            const a = make('a');
            a.href = '#' + slug;
            a.append(make('strong', topic.title), make('span', topic.summary));
            index.append(a);
          }
          article.append(index);
        } else if (page === 'commands') {
          target = reference(item, version) || main;
        }
      }
    }
    if (location.protocol === 'file:') {
      // file: links can open JSON in the current tab and lose the lesson.
      // Keep ordinary relative URLs for hosted downloads and the ZIP.
      for (const link of all('a[download]')) {
        const name = link.download;
        if (link.getAttribute('href') === name && Object.prototype.hasOwnProperty.call(catalog.localDownloads, name))
          link.href = 'data:application/octet-stream;base64,' + catalog.localDownloads[name];
      }
    }
    for (const link of all('a[href*="#"]')) {
      const raw = link.getAttribute('href');
      if (raw.startsWith('docs/index.html#')) {
        link.href = 'docs/index.html' + url('guide', edition ? version : first);
        continue;
      }
      if (!raw.startsWith('#') && !raw.startsWith('../index.html#')) continue;
      const [slug, , key] = raw.split('#')[1].split('/');
      if (slug !== 'main' && !link.hasAttribute('data-fixed')) link.href = url(slug, edition ? version : first, key);
      if (!link.closest('nav')) continue;
      if (slug === page || (slug === 'guide' && !start && page !== 'updates')) link.setAttribute('aria-current','page');
      else link.removeAttribute('aria-current');
    }
    if (moveFocus || target !== main) {
      target.focus({preventScroll:true});
      if (target === main) window.scrollTo(0,0);
      else target.scrollIntoView({block:'center'});
    }
  }
  menu.onchange = () => {
    const {page, item} = current();
    location.hash = url(page, menu.value, item);
  };
  window.addEventListener('hashchange', () => {
    if (location.hash !== '#main') render(true);
  });
  one('.skip').onclick = event => {
    event.preventDefault();
    main.focus();
    main.scrollIntoView();
  };


  const dialog = $('finder');
  const input = $('query');
  const matches = $('matches');
  const lookup = [
    ...Object.entries(topics).map(([page, t]) => ({
      page, title:t.title, text:t.summary, tags:t.tags
    })),
    ...commands.map(c => ({page:'commands', id:c.id, title:c.title, text:c.group + ' · ' + c.text, tags:''}))
  ];
  const normalize = s => s.toLowerCase().replace(/[_\s-]+/g,' ').trim();
  function search() {
    const version = menu.value || first;
    const pattern = normalize(input.value);
    const words = [...new Set(pattern.split(' '))];
    const found = [];
    for (const record of lookup) {
      if (!pattern && record.id) continue;
      const title = normalize(record.title);
      const terms = normalize([record.title, record.text, record.tags].join(' '));
      if (!words.every(w => terms.includes(w))) continue;
      const score = !pattern ? 0 : title === pattern ? 4 : title.startsWith(pattern) ? 3 :
        title.includes(pattern) ? 2 : terms.includes(pattern) ? 1 : 0;
      found.push({score, record});
    }
    found.sort((a,b) => b.score - a.score);
    matches.replaceChildren();
    $('hits').textContent = found.length ? found.length + (found.length === 1 ? ' result' : ' results') + ' for ' + version :
      'No matches. Try “blank title”, “Studio” or “MCP”.';
    for (const {record} of found) {
      const link = make('a', record.title);
      link.href = url(record.page, version, record.id);
      link.append(make('small', record.text));
      link.onclick = () => {
        dialog.close();
        if (link.hash === location.hash) render(true);
      };
      matches.append(link);
    }
    dialog.scrollTop = 0;
  }
  function openSearch() {
    input.value = '';
    search();
    dialog.showModal();
    input.focus();
  }
  input.oninput = search;
  dialog.onkeydown = event => {
    if (event.key === 'Escape' && !event.isComposing) {
      event.preventDefault();
      dialog.close();
      return;
    }
    if (event.key === 'Enter' && event.target === input) {
      event.preventDefault();
      if (matches.firstChild) matches.firstChild.click();
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      const items = [input, ...matches.children];
      const i = items.indexOf(event.target);
      items[(i + (event.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length].focus();
    }
  };
  document.addEventListener('click', event => {
    const action = event.target.closest('[data-action]')?.dataset.action;
    if (action === 'search') openSearch();
    if (action === 'close') dialog.close();
    if (action === 'theme') {
      const root = document.documentElement;
      const next = root.dataset.theme === 'dark' ? 'light' : 'dark';
      root.dataset.theme = next;
      const label = next === 'light' ? 'Use dark colors' : 'Use light colors';
      $('theme').setAttribute('aria-label', label);
      $('theme').title = label;
    }
  });
  document.addEventListener('keydown', e => {
    if (e.defaultPrevented || dialog.open || e.isComposing || e.altKey || e.shiftKey) return;
    const typing = e.target.closest('input,select,textarea,video,[contenteditable]');
    if ((e.key.toLowerCase() === 'k' && (e.metaKey || e.ctrlKey)) ||
        (!typing && e.key === '/' && !e.metaKey && !e.ctrlKey)) {
      e.preventDefault();
      openSearch();
    }
  });
  render(false);
})();
