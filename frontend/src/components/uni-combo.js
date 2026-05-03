// ---------------------------------------------------------------------------
// uni-combo.js — Reusable searchable university combo-box
// ---------------------------------------------------------------------------

/**
 * Curated list of university names used as autocomplete suggestions in the
 * institution combo-box. Covers institutions in Turkey, the USA, the UK,
 * mainland Europe, Asia/Pacific, and Canada.
 *
 * @type {string[]}
 */
export const UNIVERSITIES = [
  // Turkey
  "Bilkent University",
  "Middle East Technical University",
  "Boğaziçi University",
  "Istanbul Technical University",
  "Hacettepe University",
  "Ankara University",
  "Istanbul University",
  "Koç University",
  "Sabancı University",
  "Yıldız Technical University",
  "Gazi University",
  "Dokuz Eylül University",
  "Ege University",
  "Çukurova University",
  "Selçuk University",
  "Marmara University",
  "Atılım University",
  "TOBB University of Economics and Technology",
  "Bahçeşehir University",
  "Istanbul Medipol University",
  // USA
  "Massachusetts Institute of Technology",
  "Stanford University",
  "Harvard University",
  "California Institute of Technology",
  "University of California, Berkeley",
  "Princeton University",
  "Yale University",
  "Columbia University",
  "University of Chicago",
  "Cornell University",
  "University of Michigan",
  "Carnegie Mellon University",
  "University of Texas at Austin",
  "Georgia Institute of Technology",
  "University of Washington",
  "University of Illinois Urbana-Champaign",
  "Purdue University",
  "New York University",
  // UK
  "University of Oxford",
  "University of Cambridge",
  "Imperial College London",
  "University College London",
  "University of Edinburgh",
  "King's College London",
  "University of Manchester",
  // Europe
  "ETH Zurich",
  "Technical University of Munich",
  "Delft University of Technology",
  "KU Leuven",
  "Sorbonne University",
  "EPFL",
  "University of Amsterdam",
  "Humboldt University of Berlin",
  "Uppsala University",
  // Asia & Pacific
  "National University of Singapore",
  "Nanyang Technological University",
  "Tsinghua University",
  "Peking University",
  "University of Tokyo",
  "Seoul National University",
  "Indian Institute of Technology Bombay",
  "Indian Institute of Technology Delhi",
  "University of Melbourne",
  "University of Sydney",
  // Canada
  "University of Toronto",
  "McGill University",
  "University of British Columbia",
  "Waterloo University",
];

export const DEPARTMENTS = [
  "Computer Engineering",
  "Computer Science",
  "Electrical and Electronics Engineering",
  "Electrical Engineering",
  "Electronics Engineering",
  "Mechanical Engineering",
  "Industrial Engineering",
  "Civil Engineering",
  "Chemical Engineering",
  "Biomedical Engineering",
  "Software Engineering",
  "Information Systems",
  "Information Technologies",
  "Mathematics",
  "Physics",
  "Chemistry",
  "Biology",
  "Molecular Biology and Genetics",
  "Bioinformatics",
  "Statistics",
  "Applied Mathematics",
  "Cognitive Science",
  "Artificial Intelligence",
  "Data Science",
  "Cybersecurity",
  "Aerospace Engineering",
  "Materials Science and Engineering",
  "Environmental Engineering",
  "Architecture",
  "Management",
  "Economics",
  "Psychology",
  "Linguistics",
  "Philosophy",
  "Medicine",
  "Pharmacy",
  "Nursing",
  "Law",
  "Education",
];

// Valid institution chars: letters (incl. accented), digits, space, - ' . , ( ) &
// Must start with a letter, minimum 4 characters.
const NAME_REGEX = /^[A-Za-zÀ-ÿ][A-Za-zÀ-ÿ0-9\s'\-.,()&]{3,}$/;

export function validateUni(value) {
  if (!value || value.length < 4) return "Institution name must be at least 4 characters.";
  if (!NAME_REGEX.test(value))
    return "Enter a valid institution name (letters, spaces, hyphens and dots only).";
  return null;
}

export function validateDept(value) {
  if (!value || value.length < 3) return "Department name must be at least 3 characters.";
  if (!NAME_REGEX.test(value))
    return "Enter a valid department name (letters, spaces, hyphens and dots only).";
  return null;
}

/**
 * Wire a searchable combo-box.
 * @param {string} inputId    — id of the <input> element
 * @param {string} dropdownId — id of the <ul> element
 * @param {string} wrapId     — id of the wrapper (used to detect outside clicks)
 * @param {string[]} list     — suggestions array
 */
function initCombo(inputId, dropdownId, wrapId, list) {
  const input = document.getElementById(inputId);
  const dropdown = document.getElementById(dropdownId);
  if (!input || !dropdown) return;

  let activeIdx = -1;

  function renderList(matches) {
    if (!matches.length) {
      dropdown.classList.add("hidden");
      return;
    }
    activeIdx = -1;
    dropdown.innerHTML = matches
      .map((u) => `<li role="option" data-value="${u}" tabindex="-1">${u}</li>`)
      .join("");
    dropdown.classList.remove("hidden");

    dropdown.querySelectorAll("li").forEach((li) => {
      li.addEventListener("mousedown", (e) => {
        e.preventDefault();
        input.value = li.dataset.value;
        dropdown.classList.add("hidden");
        input.setCustomValidity("");
      });
    });
  }

  function highlight(idx) {
    const items = dropdown.querySelectorAll("li");
    items.forEach((li, i) => li.classList.toggle("active", i === idx));
    if (items[idx]) items[idx].scrollIntoView({ block: "nearest" });
  }

  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    input.setCustomValidity("");
    if (q.length < 2) {
      dropdown.classList.add("hidden");
      return;
    }
    const matches = list.filter((u) => u.toLowerCase().includes(q)).slice(0, 8);
    renderList(matches);
  });

  input.addEventListener("keydown", (e) => {
    const items = dropdown.querySelectorAll("li");
    if (!items.length) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      activeIdx = Math.min(activeIdx + 1, items.length - 1);
      highlight(activeIdx);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      activeIdx = Math.max(activeIdx - 1, 0);
      highlight(activeIdx);
    } else if (e.key === "Enter" && activeIdx >= 0) {
      e.preventDefault();
      input.value = items[activeIdx].dataset.value;
      dropdown.classList.add("hidden");
    } else if (e.key === "Escape") {
      dropdown.classList.add("hidden");
    }
  });

  document.addEventListener("click", (e) => {
    if (!e.target.closest(`#${wrapId}`)) dropdown.classList.add("hidden");
  });
}

export function initUniCombo(inputId, dropdownId, wrapId) {
  initCombo(inputId, dropdownId, wrapId, UNIVERSITIES);
}

export function initDeptCombo(inputId, dropdownId, wrapId) {
  initCombo(inputId, dropdownId, wrapId, DEPARTMENTS);
}
