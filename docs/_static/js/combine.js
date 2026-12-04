// Combine mode: the panel of several datasets together. combine-panel.js builds the
// panel; these functions work out its text from each card's facts (gallery.py,
// combine_facts: tracks, seconds, sample_rates, size, tasks, notes) and its plots
// pooled from each card's (gallery.py, plot_grid; charts.js draws them).
(function () {
    const GROUPED = new Intl.NumberFormat("en-US"); // 1,000

    // " (2 of 3 datasets)" when only some of the datasets know a value
    function coverage(known, total) {
        return known < total ? ` (${known} of ${total} datasets)` : "";
    }

    // '123,537 hours' from 1,000 hours up, '6.7 hours' from one hour up, else
    // '23.6 min' (as gallery.py's duration)
    function duration(seconds) {
        const hours = seconds / 3600;
        if (Number(hours.toFixed(1)) >= 1000) return `${GROUPED.format(Math.round(hours))} hours`;
        return hours >= 1 ? `${hours.toFixed(1)} hours` : `${(seconds / 60).toFixed(1)} min`;
    }

    // '3.3 GB' in decimal units (as gallery.py's size_text)
    const SIZE_UNITS = ["B", "kB", "MB", "GB", "TB"];
    function sizeText(size) {
        let unit = 0;
        while (Number(size.toFixed(1)) >= 1000 && unit < SIZE_UNITS.length - 1) {
            size /= 1000;
            unit++;
        }
        return `${size.toFixed(1)} ${SIZE_UNITS[unit]}`;
    }

    // The At a glance rows of a combination, as [label, value] pairs. A value
    // adds up (or lists) what the datasets know, and says how many know it when
    // not all do; null when none does.
    function glanceRows(facts) {
        const n = facts.length;
        const known = (key) => facts.map((f) => f[key]).filter((v) => v != null);
        const sum = (values) => values.reduce((total, v) => total + v, 0);
        const tracks = known("tracks");
        const rates = known("sample_rates");
        const seconds = known("seconds");
        const sizes = known("size");
        const withTasks = facts.filter((f) => f.tasks.length);
        const tasks = [...new Set(withTasks.flatMap((f) => f.tasks))];
        // most common first, as on a card
        const labels = poolCounts(rates.map(Object.entries)).sort((a, b) => b[1] - a[1]).map(([label]) => label);
        return [
            ["Tracks", tracks.length ? GROUPED.format(sum(tracks)) + coverage(tracks.length, n) : null],
            ["Sample rate", rates.length ? labels.join(", ") + coverage(rates.length, n) : null],
            ["Total duration", seconds.length ? duration(sum(seconds)) + coverage(seconds.length, n) : null],
            ["Size", sizes.length ? sizeText(sum(sizes)) + coverage(sizes.length, n) : null],
            ["Tasks", tasks.length ? tasks.join(", ") + coverage(withTasks.length, n) : null],
        ];
    }

    // Each dataset's notes, with its name in front: "orchset: no statistics yet."
    function namedNotes(datasets) {
        return datasets.flatMap(({ name, notes }) =>
            notes.map((text) => `${name}: ${text.charAt(0).toLowerCase()}${text.slice(1)}`)
        );
    }

    // --- Pooled plots ---------------------------------------------------------

    const MAX_BINS = 25; // as scripts/stats/histograms.py: a pooled histogram has no more bars either
    const clean = (x) => Number(x.toFixed(10)); // float noise off: 0.6000000000000001 -> 0.6
    const atMost = (a, b) => a <= b + 1e-9 * Math.max(1, Math.abs(a), Math.abs(b));

    // Bar widths, smallest first: 1, 2 or 5 × 10ⁿ (scripts/stats/histograms.py's)
    function* tidyWidths() {
        for (let e = -10; e < 30; e++) for (const step of [1, 2, 5]) yield clean(step * 10 ** e);
    }

    // Bar widths for times in seconds, smallest first: 1, 2 or 5 × 10ⁿ under a
    // second, then by the clock: 1, 2, 5, 10, 15, 30 seconds, the same in minutes,
    // then 1, 2 or 5 × 10ⁿ hours
    function* clockWidths() {
        for (let e = -10; e < 0; e++) for (const step of [1, 2, 5]) yield clean(step * 10 ** e);
        for (const unit of [1, 60]) for (const step of [1, 2, 5, 10, 15, 30]) yield step * unit;
        for (let e = 0; e < 30; e++) for (const step of [1, 2, 5]) yield clean(step * 10 ** e * 3600);
    }

    // Edges a histogram can be pooled on, finest first. Evenly spaced ones
    // (scripts/stats/histograms.py) sit on multiples of their width: the
    // candidates are multiples of each of widths(), from the widest of the
    // histograms up. Log ones sit on 1, 2, 5 × 10ⁿ, or on whole decades.
    function* candidateEdges(hists, widths = tidyWidths) {
        const lo = Math.min(...hists.map((h) => h.edges[0]));
        const hi = Math.max(...hists.map((h) => h.edges.at(-1)));
        const even = (edges) => edges.every((e, i) => i < 2 || Math.abs(e - edges[i - 1] - (edges[1] - edges[0])) < 1e-9 * Math.max(1, Math.abs(e)));
        if (hists.every((h) => even(h.edges))) {
            const widest = Math.max(...hists.map((h) => h.edges[1] - h.edges[0]));
            for (const width of widths()) {
                if (!atMost(widest, width)) continue;
                const first = Math.floor(lo / width + 1e-9), last = Math.ceil(hi / width - 1e-9);
                if (last - first > MAX_BINS) continue; // too many bars: no need to list them
                yield Array.from({ length: Math.max(last - first, 1) + 1 }, (_, i) => clean((first + i) * width));
            }
        } else if (lo > 0) {
            for (const steps of [[1, 2, 5], [1]]) {
                const grid = [];
                for (let e = Math.floor(Math.log10(lo)) - 1; e <= Math.ceil(Math.log10(hi)); e++) {
                    grid.push(...steps.map((step) => clean(step * 10 ** e)));
                }
                const start = Math.max(...grid.filter((g) => atMost(g, lo)));
                const end = Math.min(...grid.filter((g) => atMost(hi, g)));
                yield grid.filter((g) => atMost(start, g) && atMost(g, end));
            }
        }
    }

    // The counts of hist on the given edges, or null when one of its bars would be split
    function rebin(hist, edges) {
        const counts = edges.slice(1).map(() => 0);
        let j = 0;
        for (let i = 0; i < hist.counts.length; i++) {
            const a = hist.edges[i], b = hist.edges[i + 1];
            while (j < counts.length && atMost(edges[j + 1], a)) j++; // to the bar that holds a
            if (j === counts.length || !atMost(edges[j], a) || !atMost(b, edges[j + 1])) return null;
            counts[j] += hist.counts[i];
        }
        return counts;
    }

    // The finest edges every bar of each histogram fits into whole, at most
    // MAX_BINS bars, and each histogram's counts on them; null when there are none
    function sharedBins(hists, widths = tidyWidths) {
        for (const edges of candidateEdges(hists, widths)) {
            if (edges.length - 1 > MAX_BINS) continue;
            const each = hists.map((h) => rebin(h, edges));
            if (!each.some((counts) => counts === null)) return { edges, each };
        }
        return null;
    }

    const SECONDS = { s: 1, min: 60, h: 3600 }; // the time units, in seconds

    // Histograms in different time units on shared bars: each in seconds (exact:
    // its edges times 60 or 3600), on clockWidths. In seconds when every value is
    // under 10 minutes (the last bar ends by 600 s), else in minutes. null when
    // they are not all times, or cannot be pooled exactly.
    function timeBins(hists) {
        if (!hists.every((h) => SECONDS[h.unit])) return null;
        const inSeconds = hists.map((h) => ({ ...h, edges: h.edges.map((e) => clean(e * SECONDS[h.unit])) }));
        const bins = sharedBins(inSeconds, clockWidths);
        if (!bins) return null;
        if (atMost(bins.edges.at(-1), 600)) return { unit: "s", ...bins };
        return { unit: "min", edges: bins.edges.map((e) => clean(e / 60)), each: bins.each };
    }

    // Histograms on shared bars, {unit, edges, each}: of one unit, on
    // sharedBins in that unit; of different time units, on timeBins. null
    // when they cannot be pooled exactly.
    function pooledBins(hists) {
        if (hists.every((h) => h.unit === hists[0].unit)) {
            const bins = sharedBins(hists);
            return bins && { unit: hists[0].unit, ...bins };
        }
        return timeBins(hists);
    }

    const isGrid = (data) => !Array.isArray(data) && "width" in data; // {unit, width, counts as [start, count] pairs}
    const isPoints = (data) => !Array.isArray(data) && "points" in data; // {points: [[x, y], ...]}

    // Grids of one width added up, bin by bin, lowest first; null when their
    // widths differ (a bin is never split)
    function poolGrids(grids) {
        const { unit, width } = grids[0];
        if (!grids.every((g) => g.width === width)) return null;
        const total = new Map();
        for (const grid of grids) {
            for (const [start, count] of grid.counts) total.set(start, (total.get(start) || 0) + count);
        }
        return { unit, width, counts: [...total].sort((a, b) => a[0] - b[0]) };
    }

    const addUp = (each) => each[0].map((_, i) => each.reduce((sum, counts) => sum + counts[i], 0));

    // Histograms added up, on pooledBins: no count is split or guessed. null
    // when they cannot be.
    function poolHistograms(hists) {
        const bins = pooledBins(hists);
        return bins && { unit: bins.unit, edges: bins.edges, counts: addUp(bins.each) };
    }

    // Counts fields ([label, count] pairs) added up, label by label
    function poolCounts(fields) {
        const total = new Map();
        for (const pairs of fields) {
            for (const [label, count] of pairs) total.set(label, (total.get(label) || 0) + count);
        }
        return [...total];
    }

    // The colour a dataset gets when it joins a combination: the first slot
    // (0, 1, 2, …; colourOf) that no dataset in it has (taken), 0 being the
    // single panel's purple. It keeps that colour until it leaves.
    function nextColour(taken) {
        let slot = 0;
        while (taken.includes(slot)) slot++;
        return slot;
    }

    const PURPLE = "#a054d8"; // the single panel's colour, slot 0's
    // the colours the other slots are picked from, in OKLCH: [from, to, step]
    // lightness and chroma (none so pale it vanishes, so dark it reads black,
    // or so strong it glares), every HUE_STEP degrees of hue
    const LIGHTNESS = [0.45, 0.77, 0.03], CHROMA = [0.12, 0.24, 0.02], HUE_STEP = 3;
    // how far apart two colours must be to tell them apart (OKLab distance ×100):
    // with normal vision, and with red-green colour blindness
    const NORMAL_APART = 15, COLOUR_BLIND_APART = 8;
    // red-green colour blindness (protan, deutan) on linear RGB, Machado et al. 2009
    const COLOUR_BLIND = [
        [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
        [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.01182, 0.04294, 0.968881]],
    ];
    const WHITE = "#ffffff", INK = "#0f172a";

    // from to to (both in) by step, without the drift of adding the step up
    const range = ([from, to, step]) => Array.from({ length: Math.floor((to - from) / step + 1e-9) + 1 }, (_, i) => from + i * step);

    // linear RGB of an OKLCH colour, channels outside 0 to 1 when sRGB has no such colour
    function linearOf(lightness, chroma, hue) {
        const a = chroma * Math.cos((hue * Math.PI) / 180), b = chroma * Math.sin((hue * Math.PI) / 180);
        const l = (lightness + 0.3963377774 * a + 0.2158037573 * b) ** 3;
        const m = (lightness - 0.1055613458 * a - 0.0638541728 * b) ** 3;
        const s = (lightness - 0.0894841775 * a - 1.291485548 * b) ** 3;
        return [
            4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
        ];
    }

    // "#rrggbb" of linear RGB, and back
    const hexOf = (linear) =>
        "#" + linear.map((c) => Math.round((c <= 0.0031308 ? 12.92 * c : 1.055 * c ** (1 / 2.4) - 0.055) * 255).toString(16).padStart(2, "0")).join("");
    const linearOfHex = (hex) =>
        [1, 3, 5].map((i) => {
            const c = parseInt(hex.slice(i, i + 2), 16) / 255;
            return c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        });

    // OKLab of linear RGB
    function oklab([r, g, b]) {
        const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
        const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
        const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
        return [
            0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
            1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
            0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
        ];
    }

    // A "#rrggbb" colour as seen with normal vision, then with each red-green
    // colour blindness: [{hex, views: OKLab of each}]
    function seen(hex) {
        const linear = linearOfHex(hex);
        const blind = COLOUR_BLIND.map((m) => m.map((row) => Math.min(1, Math.max(0, row[0] * linear[0] + row[1] * linear[1] + row[2] * linear[2]))));
        return { hex, views: [linear, ...blind].map(oklab) };
    }

    // How far apart two colours (seen) are, in the view that tells them apart
    // least; 1 or more: far enough (NORMAL_APART, COLOUR_BLIND_APART)
    function apart(a, b) {
        return Math.min(
            ...a.views.map((view, i) => (100 * Math.hypot(...view.map((x, k) => x - b.views[i][k]))) / (i ? COLOUR_BLIND_APART : NORMAL_APART))
        );
    }

    // The slots' colours so far (colourOf adds more as needed): purple, then
    // each the candidate (LIGHTNESS, CHROMA, HUE_STEP) farthest (apart) from
    // all before it. nearest: each candidate's distance to the closest one taken.
    const palette = [PURPLE];
    let candidates = null, nearest = null;
    function pickNext() {
        if (!candidates) {
            candidates = [];
            for (const lightness of range(LIGHTNESS))
                for (const chroma of range(CHROMA))
                    for (let hue = 0; hue < 360; hue += HUE_STEP) {
                        const linear = linearOf(lightness, chroma, hue);
                        if (linear.every((c) => c >= 0 && c <= 1)) candidates.push(seen(hexOf(linear)));
                    }
            const first = seen(PURPLE);
            nearest = candidates.map((c) => apart(c, first));
        }
        let best = 0;
        nearest.forEach((d, i) => d > nearest[best] && (best = i));
        palette.push(candidates[best].hex);
        const taken = candidates[best];
        candidates.forEach((c, i) => (nearest[i] = Math.min(nearest[i], apart(c, taken))));
    }

    // WCAG relative luminance of a "#rrggbb" colour
    function luminance(hex) {
        const [r, g, b] = linearOfHex(hex);
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
    }

    // A slot's colour (nextColour): slot 0 the single panel's purple, every
    // other the colour farthest from all the slots before it, with normal
    // vision and red-green colour blindness alike, picked over hue, lightness
    // and chroma (pickNext). Any number of slots get one; the more there are,
    // the closer they come (8 still well apart, 12 about as far as colour goes).
    // Returns {fill: "#rrggbb", ink: the text on it, white or near black, whichever reads better}.
    function colourOf(slot) {
        while (palette.length <= slot) pickNext();
        const fill = palette[slot];
        const y = luminance(fill), contrast = (ink) => (Math.max(y, luminance(ink)) + 0.05) / (Math.min(y, luminance(ink)) + 0.05);
        return { fill, ink: contrast(WHITE) >= contrast(INK) ? WHITE : INK };
    }

    // What plots must share, past their type and field, to be pooled: counts
    // and points any; a grid its unit; a histogram its unit, any time units matching (timeBins)
    const shapeKey = (data) =>
        Array.isArray(data) ? "counts" : isPoints(data) ? "points" : isGrid(data) ? `grid ${data.unit}` : SECONDS[data.unit] ? "time" : data.unit;
    const matchKey = (p) => [p.type, p.field, shapeKey(p.data)].join("|");
    // the audio's first, then the types A–Z, then the circles (types A–Z), as gallery.py's ordered_plots
    const typeRank = (p) => (p.circle ? `2${p.type}` : p.type ? `1${p.type}` : "0");

    // The property a dataset adds to a plot: the one picked on it
    // (picks[pickKey][name]), else its first, the one with the most annotations
    // (gallery.py's ordered_plots lists it first)
    const pickOf = (picks, pickKey, name, props) => {
        const picked = picks[pickKey] && picks[pickKey][name];
        return props.includes(picked) ? picked : props[0];
    };

    // Each dataset's properties in a group of plots (matchKey), in its plots'
    // order, and the one it adds (pickOf): [{name, slot, props, pick}]
    function choicesOf(members, picks, pickKey) {
        const choices = [];
        for (const m of members) {
            const choice = choices.find((c) => c.name === m.name);
            if (choice) choice.props.push(m.plot.prop);
            else choices.push({ name: m.name, slot: m.slot, props: [m.plot.prop] });
        }
        return choices.map((c) => ({ ...c, pick: pickOf(picks, pickKey, c.name, c.props) }));
    }

    // The plots of a combination, from each dataset's plots ({name, slot,
    // plots}, in the order selected; slot its colour, nextColour). Plots of the
    // same type, field and shape (matchKey) are pooled into one, its source the
    // type, after how many datasets it holds when not all do. A dataset with
    // several properties there adds one (pickOf); a pooled plot then has
    // pickKey and sources, every dataset's choicesOf, for its sources bubble
    // (charts.js, sourcesHtml; combine-panel.js keeps the picks). A plot no other dataset has, or one that
    // cannot be pooled exactly, is shown on its own, in its own unit, its source
    // starting with its dataset, and so is every plot of a property not added.
    // Every plot has parts: each dataset's own data on the plot's bars, with its
    // colour, for charts.js to stack. In the single panel's order: the audio's
    // first, then the types A–Z, then the circles; in a type the pooled ones,
    // then the others added, then the ones not added.
    function combinedPlots(datasets, picks = {}) {
        const groups = new Map(); // matchKey → [{name, slot, plot}]
        for (const { name, slot, plots } of datasets) {
            for (const plot of plots) {
                const key = matchKey(plot);
                if (!groups.has(key)) groups.set(key, []);
                groups.get(key).push({ name, slot, plot });
            }
        }
        const part = (m, data) => ({ name: m.name, slot: m.slot, data });
        const alone = (m, order) => ({ ...m.plot, source: `${m.name} · ${m.plot.source}`, pooled: false, order, parts: [part(m, m.plot.data)] });
        const out = [];
        for (const [pickKey, all] of groups) {
            const choices = choicesOf(all, picks, pickKey);
            const members = all.filter((m) => choices.find((c) => c.name === m.name).pick === m.plot.prop);
            out.push(...all.filter((m) => !members.includes(m)).map((m) => alone(m, 2)));
            const plots = members.map((m) => m.plot);
            let merged = null; // {data, parts}
            if (members.length > 1) {
                if (Array.isArray(plots[0].data)) {
                    merged = { data: poolCounts(plots.map((p) => p.data)), parts: members.map((m) => part(m, m.plot.data)) };
                } else if (isPoints(plots[0].data)) {
                    // every dataset's dots on one scatter
                    merged = { data: { points: plots.flatMap((p) => p.data.points) }, parts: members.map((m) => part(m, m.plot.data)) };
                } else if (isGrid(plots[0].data)) {
                    const data = poolGrids(plots.map((p) => p.data));
                    if (data) merged = { data, parts: members.map((m) => part(m, m.plot.data)) };
                } else {
                    const bins = pooledBins(plots.map((p) => p.data));
                    if (bins) {
                        const on = (counts) => ({ unit: bins.unit, edges: bins.edges, counts });
                        merged = { data: on(addUp(bins.each)), parts: members.map((m, i) => part(m, on(bins.each[i]))) };
                    }
                }
            }
            if (merged) {
                const counted = plots.every((p) => p.counted === plots[0].counted) ? plots[0].counted : "values";
                const coverage = members.length < datasets.length ? `${members.length} of ${datasets.length} · ` : "";
                const source = coverage + (plots[0].type || plots[0].source); // the audio's has no type
                const choosing = choices.some((c) => c.props.length > 1); // a bubble only when there is a choice
                const sources = choosing ? { pickKey, sources: choices } : {};
                out.push({ ...plots[0], ...merged, ...sources, counted, source, pooled: true, order: 0 });
            } else {
                out.push(...members.map((m) => alone(m, 1)));
            }
        }
        // Array sort is stable: the first-seen order stays inside a rank
        return out.sort((a, b) => {
            const [ra, rb] = [typeRank(a), typeRank(b)];
            return ra < rb ? -1 : ra > rb ? 1 : a.order - b.order;
        });
    }

    const combine = { glanceRows, namedNotes, poolHistograms, poolGrids, poolCounts, nextColour, colourOf, combinedPlots };
    if (typeof module !== "undefined" && module.exports) {
        module.exports = combine; // Node, for the tests
    } else {
        window.mirdataCombine = combine;
    }
})();
