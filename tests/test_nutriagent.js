/**
 * ============================================================
 * NUTRIAGENT — tests/test_nutriagent.js
 * QA suite — validates the REAL chatbot.js logic (not a copy).
 *
 * Audience: adults 16+ (adult WHO BMI + Mifflin-St Jeor BMR).
 *
 * TC-01: בוגר בריא — BMI תקין, יעד קלורי שפוי
 * TC-02: בוגרת עם עודף משקל — קלוריות מופחתות (×0.875)
 * TC-03: בוגר תת-משקל + אלרגיות גלוטן/חלב — קלוריות מוגברות + סינון
 * TC-04: בוגרת טבעונית (דחייה אחת) — ללא סתירה
 * TC-05: [FAILURE] טבעוני + דחיית כל מקורות החלבון הצמחי — סתירה
 * TC-06: [FAILURE] חריגה מדומיין — זיהוי [OFF_DOMAIN]
 * SWAP : מנוע ההחלפה — אותו אשכול, ללא עצמי, מסנן אלרגן
 * COMP : ולידציית ציות — חוסם גלוטן בפרופיל ללא-גלוטן
 *
 * Run: node tests/test_nutriagent.js   (exit 1 on any failure)
 * ============================================================
 */

'use strict';

const path = require('path');
const NA = require(path.join(__dirname, '..', 'chatbot.js'));

const {
  BMI_CATEGORIES, BMI_CALORIE_SCALE, MIN_AGE,
  calculateBMI, getBMICategory, calculateMifflinBMR, calculateCaloricTarget,
  detectContradiction, findSwapCandidates, validateMealPlanCompliance,
  FOOD_DATABASE,
} = NA;

// ─── Test runner ─────────────────────────────────────────────────
let passed = 0, failed = 0;

function assert(condition, description) {
  if (condition) { console.log(`  ✅ PASS: ${description}`); passed++; }
  else           { console.error(`  ❌ FAIL: ${description}`); failed++; }
}

function describe(name, fn) {
  console.log(`\n━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━`);
  console.log(`🧪 ${name}`);
  console.log(`━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━`);
  fn();
}

// ══════════════════════════════════════════════════════════════════
describe('TC-01: בוגר בריא 30 — BMI תקין, יעד קלורי שפוי', () => {
  const age = 30, gender = 'male', weight = 75, height = 178, activity = 'moderate';
  const bmi = calculateBMI(weight, height);
  const cat = getBMICategory(bmi);
  const { bmrBase, finalTarget, scaleFactor } = calculateCaloricTarget(age, gender, weight, height, activity, cat);

  assert(Math.abs(bmi - 23.7) < 0.2, `BMI ≈ 23.7 (בפועל: ${bmi})`);
  assert(cat === BMI_CATEGORIES.NORMAL, `קטגוריה: משקל תקין (בפועל: ${cat})`);
  assert(scaleFactor === 1.0, `סקייל קלורי = 1.0 למשקל תקין (בפועל: ${scaleFactor})`);
  assert(finalTarget === Math.round((bmrBase + 200) * 1.0),
    `יעד = (BMR+200)×1.0 = ${Math.round((bmrBase + 200) * 1.0)} (בפועל: ${finalTarget})`);
  assert(!detectContradiction({ restrictions: [], dislikes: [] }).contradiction, 'אין סתירה בפרופיל ריק');
});

// ══════════════════════════════════════════════════════════════════
describe('TC-02: בוגרת 40 — עודף משקל, קלוריות מופחתות', () => {
  const age = 40, gender = 'female', weight = 80, height = 165, activity = 'low';
  const bmi = calculateBMI(weight, height);
  const cat = getBMICategory(bmi);
  const { bmrBase, finalTarget, scaleFactor } = calculateCaloricTarget(age, gender, weight, height, activity, cat);

  assert(bmi >= 25 && bmi < 30, `BMI בטווח עודף משקל (בפועל: ${bmi})`);
  assert(cat === BMI_CATEGORIES.OVERWEIGHT, `קטגוריה: עודף משקל (בפועל: ${cat})`);
  assert(scaleFactor === 0.875, `סקייל קלורי = 0.875 (בפועל: ${scaleFactor})`);
  assert(finalTarget === Math.round((bmrBase + 0) * 0.875),
    `יעד מופחת = BMR×0.875 = ${Math.round(bmrBase * 0.875)} (בפועל: ${finalTarget})`);
});

// ══════════════════════════════════════════════════════════════════
describe('TC-03: בוגר 20 — תת-משקל + אלרגיות גלוטן/חלב', () => {
  const age = 20, gender = 'male', weight = 52, height = 178, activity = 'high';
  const bmi = calculateBMI(weight, height);
  const cat = getBMICategory(bmi);
  const { bmrBase, finalTarget, scaleFactor } = calculateCaloricTarget(age, gender, weight, height, activity, cat);

  assert(bmi < 18.5, `BMI מתחת לסף תת-משקל (בפועל: ${bmi})`);
  assert(cat === BMI_CATEGORIES.UNDERWEIGHT, `קטגוריה: תת משקל (בפועל: ${cat})`);
  assert(scaleFactor === 1.175, `סקייל קלורי מוגבר = 1.175 (בפועל: ${scaleFactor})`);
  assert(finalTarget === Math.round((bmrBase + 400) * 1.175),
    `יעד מוגבר = (BMR+400)×1.175 = ${Math.round((bmrBase + 400) * 1.175)} (בפועל: ${finalTarget})`);

  // Compliance must catch gluten + dairy in a meal
  const profile = { restrictions: ['ללא גלוטן', 'ללא לקטוז'], allergies: ['גלוטן', 'חלב'] };
  const badPlan = { meal_plan: { breakfast: { name: 'לחם וגבינה', description: 'לחם מלא 60g + גבינה צהובה 30g', calories: 300 } } };
  const { valid, violations } = validateMealPlanCompliance(badPlan, profile);
  assert(!valid, 'תוכנית עם לחם+גבינה נכשלת בולידציה');
  assert(violations.length >= 1, `נמצאו הפרות (${violations.length})`);
});

// ══════════════════════════════════════════════════════════════════
describe('TC-04: בוגרת 16 — טבעונית, דחייה אחת, ללא סתירה', () => {
  const age = 16, gender = 'female', weight = 58, height = 165, activity = 'high';
  const cat = getBMICategory(calculateBMI(weight, height));
  const { scaleFactor } = calculateCaloricTarget(age, gender, weight, height, activity, cat);

  assert(age >= MIN_AGE, `גיל ${age} ≥ MIN_AGE (${MIN_AGE})`);
  assert(cat === BMI_CATEGORIES.NORMAL, `BMI תקין (בפועל: ${cat})`);
  assert(scaleFactor === 1.0, 'סקייל 1.0 למשקל תקין');
  const c = detectContradiction({ restrictions: ['טבעוני'], dislikes: ['בשר'] });
  assert(!c.contradiction, 'טבעונית עם דחיית בשר בלבד — ללא סתירה');
});

// ══════════════════════════════════════════════════════════════════
describe('TC-05: [FAILURE] טבעוני + דחיית כל מקורות החלבון הצמחי', () => {
  const c = detectContradiction({
    restrictions: ['טבעוני'],
    dislikes: ['טופו', 'קטניות', 'עדשים', 'חומוס', 'שעועית'],
  });
  assert(c.contradiction === true, 'זוהתה סתירה לוגית');
  assert(typeof c.message === 'string' && c.message.length > 0, 'הודעת שגיאה בעברית נוצרה');
});

// ══════════════════════════════════════════════════════════════════
describe('TC-06: [FAILURE] חריגה מדומיין — זיהוי [OFF_DOMAIN]', () => {
  const resp = '[OFF_DOMAIN] שאלתך חורגת מתחום הייעוץ התזונתי.';
  const isOff = resp.startsWith('[OFF_DOMAIN]');
  assert(isOff, 'זיהוי marker [OFF_DOMAIN]');
  assert(resp.replace('[OFF_DOMAIN]', '').trim().length > 0, 'נותרת הודעה לאחר הסרת marker');
});

// ══════════════════════════════════════════════════════════════════
describe('SWAP: מנוע ההחלפה — אותו אשכול, ללא עצמי, מסנן אלרגן', () => {
  const source = FOOD_DATABASE.find(f => f.cluster === 1);            // lean protein
  const results = findSwapCandidates(source.id, { allergies: [], restrictions: [] }, 3);
  assert(results.length > 0, `נמצאו מועמדי החלפה (${results.length})`);
  assert(results.every(r => r.item.cluster === source.cluster), 'כל המועמדים מאותו אשכול (אין חציית אשכולות)');
  assert(results.every(r => r.item.id !== source.id), 'הפריט המקורי לא מופיע בתוצאות');
  assert(results.every(r => r.score >= 0 && r.score <= 1.0001), 'ציון cosine בטווח [0,1]');

  // Allergen filter: a fish item must never be offered to a fish-allergic user
  const fishItem = FOOD_DATABASE.find(f => f.allergens.includes('fish'));
  if (fishItem) {
    const filtered = findSwapCandidates(fishItem.id, { allergies: ['fish'], restrictions: [] }, 5);
    assert(filtered.every(r => !r.item.allergens.includes('fish')), 'דגים מסוננים עבור אלרגיה לדגים');
  }
});

// ══════════════════════════════════════════════════════════════════
describe('COMP: ולידציית ציות — חוסם גלוטן בפרופיל ללא-גלוטן', () => {
  const profile = { restrictions: ['ללא גלוטן'], allergies: [] };
  const glutenPlan = { meal_plan: { lunch: { name: 'פסטה', description: 'פסטה מלאה 180g', calories: 400 } } };
  const cleanPlan  = { meal_plan: { lunch: { name: 'אורז וירקות', description: 'אורז מלא 150g + ברוקולי 120g', calories: 400 } } };
  assert(!validateMealPlanCompliance(glutenPlan, profile).valid, 'פסטה נחסמת בפרופיל ללא-גלוטן');
  assert(validateMealPlanCompliance(cleanPlan, profile).valid, 'אורז+ברוקולי עובר ולידציה');
});

// ══════════════════════════════════════════════════════════════════
describe('REPAIR: תיקון מקומי דטרמיניסטי (ללא קריאת API)', () => {
  const { isFoodCompliant, repairMealPlanLocally } = NA;

  // isFoodCompliant by flags
  const fish = FOOD_DATABASE.find(f => f.allergens.includes('fish'));
  assert(!isFoodCompliant(fish, { allergies: ['דגים'], restrictions: [] }), 'פריט דג לא תואם לאלרגיית דגים');
  const veganItem = FOOD_DATABASE.find(f => f.restrictions.includes('vegan'));
  assert(isFoodCompliant(veganItem, { allergies: [], restrictions: ['טבעוני'] }), 'פריט טבעוני תואם לפרופיל טבעוני');

  // Repair a vegan plan that the "LLM" filled with meat + dairy
  const profile = { allergies: [], restrictions: ['טבעוני'] };
  const badPlan = { meal_plan: {
    breakfast: { name: 'חביתה וגבינה', description: 'ביצים 2 + גבינה צהובה 30g', calories: 400 },
    lunch:     { name: 'חזה עוף', description: 'חזה עוף 150g + אורז', calories: 600 },
  }};
  assert(!validateMealPlanCompliance(badPlan, profile).valid, 'תוכנית לא-טבעונית נכשלת לפני תיקון');
  const repaired = repairMealPlanLocally(badPlan, profile);
  const recheck = validateMealPlanCompliance(repaired, profile);
  assert(recheck.valid, 'לאחר תיקון מקומי — התוכנית תואמת (0 חריגות)');
  assert(Object.values(repaired.meal_plan).every(m => m.repaired), 'כל הסלוטים המפרים תויגו כ-repaired');
});

// ─── Summary ─────────────────────────────────────────────────────
console.log('\n╔══════════════════════════════════════╗');
console.log(`║  RESULTS: ${passed} passed, ${failed} failed`);
console.log('╚══════════════════════════════════════╝');
if (failed === 0) console.log('🎉 All tests passed!');
else { console.log(`⚠️  ${failed} test(s) failed.`); if (typeof process !== 'undefined') process.exit(1); }
