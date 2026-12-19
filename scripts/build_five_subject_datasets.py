"""Build the five original Nexora subject benchmark datasets.

The generated questions are pending human review. This script performs structural and
duplicate checks only; it does not claim educational or human verification.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "datasets" / "five_subject"
SPLIT_SEED = 20261213


def Q(topic, difficulty, qtype, question, answer, explanation, marks=1, rubric=None,
      method="normalized_match", **evaluation):
    rub = rubric or [("Correct answer", marks)]
    if sum(m for _, m in rub) != marks:
        raise ValueError(f"rubric marks do not sum to {marks}: {question[:60]}")
    ev = {"method": method, "max_score": marks}
    ev.update(evaluation)
    return {
        "topic": topic, "difficulty": difficulty, "question_type": qtype,
        "question": question, "reference_answer": answer,
        "reference_explanation": explanation,
        "max_marks": marks,
        "rubric": [{"criterion": c, "marks": m} for c, m in rub],
        "evaluation": ev,
    }


MATHEMATICS = [
    Q("Arithmetic", "easy", "calculation", "Work out 347 + 268.", "615", "Add the hundreds, tens and units with carrying: 347 + 268 = 615.", 1, method="numeric"),
    Q("Arithmetic", "easy", "calculation", "Work out 902 - 478.", "424", "902 - 478 = 424.", 1, method="numeric"),
    Q("Arithmetic", "easy", "calculation", "Work out 27 × 14.", "378", "27 × 14 = 27 × 10 + 27 × 4 = 270 + 108 = 378.", 1, method="numeric"),
    Q("Arithmetic", "easy", "calculation", "Work out 864 ÷ 12.", "72", "12 × 72 = 864, so 864 ÷ 12 = 72.", 1, method="numeric"),
    Q("Arithmetic", "medium", "calculation", "Work out (-8) + (-5) + 17.", "4", "(-8) + (-5) = -13; -13 + 17 = 4.", 1, method="numeric"),
    Q("Fractions", "medium", "calculation", "Work out 3/4 + 5/8. Give your answer as a mixed number.", "1 3/8", "3/4 = 6/8; 6/8 + 5/8 = 11/8 = 1 3/8.", 2, [("Common denominator used", 1), ("Correct sum and mixed number", 1)]),
    Q("Fractions", "easy", "calculation", "Find 2/5 of 45.", "18", "45 ÷ 5 = 9; 9 × 2 = 18.", 1, method="numeric"),
    Q("Fractions", "easy", "short_answer", "Write 0.75 as a fraction in its simplest form.", "3/4", "0.75 = 75/100 = 3/4.", 1),
    Q("Percentages", "easy", "calculation", "Find 35% of 240.", "84", "10% = 24, so 30% = 72 and 5% = 12; 72 + 12 = 84.", 1, method="numeric"),
    Q("Decimals", "easy", "calculation", "Work out 0.6 × 0.4.", "0.24", "6 × 4 = 24; two decimal places gives 0.24.", 1, method="numeric", tolerance=0.0001),
    Q("Ratio", "medium", "calculation", "Divide 64 in the ratio 3:5.", "24 and 40", "3 + 5 = 8 parts; 64 ÷ 8 = 8; 3 × 8 = 24 and 5 × 8 = 40.", 2, [("Total parts found", 1), ("Both shares correct", 1)]),
    Q("Ratio", "medium", "calculation", "A map has a scale of 1:50,000. A road measures 4 cm on the map. Find its real length in kilometres.", "2 km", "4 cm × 50,000 = 200,000 cm = 2,000 m = 2 km.", 2, [("Correct conversion", 1), ("Answer in km", 1)]),
    Q("Ratio", "medium", "calculation", "Share $360 among three people in the ratio 2:3:4.", "$80, $120 and $160", "2 + 3 + 4 = 9 parts; $360 ÷ 9 = $40; shares are $80, $120 and $160.", 2, [("Total parts and unit value", 1), ("All three shares", 1)]),
    Q("Proportion", "medium", "calculation", "Five workers take 12 days to complete a job. How long will six workers take at the same rate?", "10 days", "Work = 5 × 12 = 60 worker-days; 60 ÷ 6 = 10 days.", 2, [("Inverse proportion recognised", 1), ("Correct answer", 1)]),
    Q("Ratio", "easy", "calculation", "Paint is mixed in the ratio 2:1 (blue:white) to make 15 litres. How much blue paint is needed?", "10 litres", "3 parts = 15 litres, so 1 part = 5 litres; blue = 2 × 5 = 10 litres.", 1, method="numeric"),
    Q("Algebra", "easy", "short_answer", "Simplify 3a + 4a - 2a.", "5a", "Collect like terms: 3 + 4 - 2 = 5, so the result is 5a.", 1),
    Q("Algebra", "easy", "short_answer", "Expand 2(x + 3).", "2x + 6", "Multiply each term inside the bracket by 2: 2x + 6.", 1),
    Q("Algebra", "medium", "short_answer", "Factorise x² - 9.", "(x - 3)(x + 3)", "This is a difference of two squares: x² - 3² = (x - 3)(x + 3).", 1),
    Q("Algebra", "easy", "calculation", "Solve 4x - 7 = 21.", "x = 7", "Add 7: 4x = 28; divide by 4: x = 7.", 1, method="numeric"),
    Q("Algebra", "medium", "calculation", "If x = 3, evaluate 2x² - 5.", "13", "2 × 3² - 5 = 2 × 9 - 5 = 13.", 1, method="numeric"),
    Q("Equations", "medium", "calculation", "Solve 5x + 3 = 2x + 18.", "x = 5", "Subtract 2x: 3x + 3 = 18; subtract 3: 3x = 15; x = 5.", 2, [("Terms collected correctly", 1), ("Correct solution", 1)]),
    Q("Equations", "medium", "calculation", "Solve 2(x - 4) = 10.", "x = 9", "Divide by 2: x - 4 = 5; add 4: x = 9.", 1, method="numeric"),
    Q("Equations", "medium", "calculation", "Solve x/3 + 2 = 7.", "x = 15", "Subtract 2: x/3 = 5; multiply by 3: x = 15.", 1, method="numeric"),
    Q("Inequalities", "medium", "short_answer", "Solve the inequality 3x - 5 < 10.", "x < 5", "Add 5: 3x < 15; divide by 3: x < 5.", 1),
    Q("Inequalities", "easy", "short_answer", "Solve the inequality 2x + 1 ≥ 9.", "x ≥ 4", "Subtract 1: 2x ≥ 8; divide by 2: x ≥ 4.", 1),
    Q("Geometry", "easy", "calculation", "Two angles of a triangle are 50° and 60°. Find the third angle.", "70", "Angles in a triangle add to 180°; 180 - 50 - 60 = 70°.", 1, method="numeric"),
    Q("Geometry", "easy", "calculation", "A straight line has angles of 125° and x° on one side. Find x.", "55", "Angles on a straight line add to 180°; 180 - 125 = 55°.", 1, method="numeric"),
    Q("Geometry", "easy", "calculation", "A rectangle is 8 cm long and 5 cm wide. Find its perimeter.", "26", "Perimeter = 2(8 + 5) = 26 cm.", 1, method="numeric"),
    Q("Geometry", "easy", "calculation", "A parallelogram has base 12 cm and perpendicular height 7 cm. Find its area.", "84", "Area = base × perpendicular height = 12 × 7 = 84 cm².", 1, method="numeric"),
    Q("Geometry", "medium", "calculation", "A circle has radius 7 cm. Using π = 22/7, find its circumference.", "44", "Circumference = 2πr = 2 × 22/7 × 7 = 44 cm.", 1, method="numeric"),
    Q("Mensuration", "easy", "calculation", "Find the volume of a cube of side 4 cm.", "64", "Volume = side³ = 4³ = 64 cm³.", 1, method="numeric"),
    Q("Mensuration", "easy", "calculation", "Find the volume of a cuboid measuring 5 cm by 3 cm by 2 cm.", "30", "Volume = length × width × height = 5 × 3 × 2 = 30 cm³.", 1, method="numeric"),
    Q("Mensuration", "medium", "calculation", "A cylinder has radius 2 cm and height 10 cm. Using π = 3.14, find its volume.", "125.6", "Volume = πr²h = 3.14 × 2² × 10 = 125.6 cm³.", 2, [("Formula and substitution", 1), ("Correct value and unit", 1)], method="numeric", tolerance=0.1),
    Q("Mensuration", "easy", "calculation", "Find the area of a triangle with base 10 cm and height 6 cm.", "30", "Area = ½ × base × height = ½ × 10 × 6 = 30 cm².", 1, method="numeric"),
    Q("Mensuration", "medium", "calculation", "A trapezium has parallel sides 8 cm and 12 cm and height 5 cm. Find its area.", "50", "Area = ½(a + b)h = ½(8 + 12) × 5 = 50 cm².", 2, [("Correct formula", 1), ("Correct value", 1)], method="numeric"),
    Q("Statistics", "easy", "calculation", "Find the mean of 4, 7, 9 and 10.", "7.5", "Sum = 30; mean = 30 ÷ 4 = 7.5.", 1, method="numeric", tolerance=0.001),
    Q("Statistics", "easy", "calculation", "Find the median of 3, 8, 5, 9 and 2.", "5", "In order: 2, 3, 5, 8, 9; the middle value is 5.", 1, method="numeric"),
    Q("Statistics", "easy", "calculation", "Find the mode of 2, 4, 4, 6, 4 and 8.", "4", "4 occurs three times, more than any other value.", 1, method="numeric"),
    Q("Statistics", "easy", "calculation", "Find the range of 12, 5, 9 and 20.", "15", "Range = largest - smallest = 20 - 5 = 15.", 1, method="numeric"),
    Q("Statistics", "medium", "calculation", "Five numbers have a mean of 6. One number is 10. Find the sum of the other four numbers.", "20", "Total = 5 × 6 = 30; other four sum to 30 - 10 = 20.", 1, method="numeric"),
    Q("Probability", "easy", "short_answer", "A fair six-sided die is rolled once. What is the probability of getting an even number?", "1/2", "There are three even numbers (2, 4, 6) out of six outcomes, so 3/6 = 1/2.", 1),
    Q("Probability", "easy", "short_answer", "A fair coin is tossed twice. What is the probability of getting two heads?", "1/4", "The four equally likely outcomes are HH, HT, TH and TT; only HH is favourable.", 1),
    Q("Probability", "easy", "short_answer", "A bag contains 3 red and 2 blue balls. One ball is chosen at random. Find P(red).", "3/5", "There are 5 balls in total and 3 are red, so P(red) = 3/5.", 1),
    Q("Probability", "easy", "short_answer", "One card is drawn from a standard pack of 52. Find the probability that it is a heart.", "1/4", "There are 13 hearts in 52 cards: 13/52 = 1/4.", 1),
    Q("Probability", "medium", "short_answer", "A spinner has equally likely numbers 1 to 8. Find the probability of getting a number greater than 5.", "3/8", "The favourable numbers are 6, 7 and 8: 3 out of 8.", 1),
    Q("Word problems", "easy", "calculation", "Three pens cost $2.50 each and a book costs $4.00. Find the total cost.", "11.50", "3 × $2.50 = $7.50; $7.50 + $4.00 = $11.50.", 1, method="numeric", tolerance=0.001),
    Q("Word problems", "easy", "calculation", "A car travels 180 km in 3 hours. Find its average speed in km/h.", "60", "Average speed = distance ÷ time = 180 ÷ 3 = 60 km/h.", 1, method="numeric"),
    Q("Word problems", "medium", "calculation", "Tariro saves $15 each week. How many weeks will it take to save $180?", "12", "180 ÷ 15 = 12 weeks.", 1, method="numeric"),
    Q("Word problems", "medium", "calculation", "A tank is 2/5 full. Adding 30 litres fills it completely. Find the capacity of the tank.", "50", "The 30 litres fill the remaining 3/5, so 1/5 = 10 litres and the capacity is 50 litres.", 2, [("Fraction remaining identified", 1), ("Correct capacity", 1)], method="numeric"),
    Q("Word problems", "easy", "calculation", "A $80 item is reduced by 20%. Find the new price.", "64", "20% of $80 = $16; $80 - $16 = $64.", 1, method="numeric", tolerance=0.001),
]

ENGLISH = [
    Q("Grammar", "easy", "short_answer", "Write the plural form of 'child'.", "children", "The plural of child is children, an irregular plural.", 1),
    Q("Grammar", "easy", "multiple_choice", "Choose the correct verb: She ___ to school every day. (go / goes)", "goes", "The third-person singular present tense takes 'goes'.", 1),
    Q("Grammar", "easy", "short_answer", "Choose the correct article: I ate ___ apple. (a / an)", "an", "Use 'an' before a vowel sound.", 1),
    Q("Grammar", "medium", "short_answer", "Choose the correct pronoun: Between you and ___, the plan is sound. (I / me)", "me", "After the preposition 'between', the object pronoun 'me' is required.", 1),
    Q("Grammar", "medium", "short_answer", "Put the adjectives in the correct order: wooden, old, beautiful, table.", "a beautiful old wooden table", "Opinion precedes age, which precedes material in standard adjective order.", 1),
    Q("Grammar", "easy", "short_answer", "Write the comparative form of 'good'.", "better", "Good has the irregular comparative 'better'.", 1),
    Q("Grammar", "medium", "short_answer", "Write the superlative form of 'far' when referring to distance.", "farthest", "Farthest (or furthest) is the superlative of far; farthest is usual for physical distance.", 1),
    Q("Grammar", "easy", "short_answer", "Complete with the correct preposition: She is interested ___ science.", "in", "The standard collocation is 'interested in'.", 1),
    Q("Grammar", "medium", "short_answer", "Join the ideas using a suitable conjunction: I was tired. I finished my homework.", "I was tired, but I finished my homework.", "A contrast conjunction such as 'but' or 'although' links the two ideas correctly.", 1),
    Q("Grammar", "easy", "short_answer", "Add the correct question tag: You are coming, ___?", "aren't you", "The statement uses 'are', so the negative tag is 'aren't you'.", 1),
    Q("Parts of speech", "easy", "short_answer", "Identify the noun in: The brave soldiers marched.", "soldiers", "Soldiers names the people who marched.", 1),
    Q("Parts of speech", "easy", "short_answer", "Identify the adverb in: She spoke softly.", "softly", "Softly modifies the verb 'spoke'.", 1),
    Q("Parts of speech", "easy", "short_answer", "Identify the adjective in: The ancient bridge collapsed.", "ancient", "Ancient describes the noun 'bridge'.", 1),
    Q("Parts of speech", "easy", "short_answer", "Identify the pronoun in: They arrived late.", "They", "They replaces the names of the people.", 1),
    Q("Parts of speech", "easy", "short_answer", "Identify the verb in: Birds sing at dawn.", "sing", "Sing is the action performed by the birds.", 1),
    Q("Tenses", "easy", "short_answer", "Write the past simple form of 'go'.", "went", "Go has the irregular past simple 'went'.", 1),
    Q("Tenses", "medium", "short_answer", "Complete: They ___ lived here since 2020. (have / has)", "have", "With the plural subject 'they', use 'have'.", 1),
    Q("Tenses", "easy", "short_answer", "Complete with the future form: She ___ call you tomorrow.", "will", "Will + base verb expresses a future action.", 1),
    Q("Tenses", "medium", "short_answer", "Complete: I ___ reading when he arrived. (was / were)", "was", "The singular subject 'I' takes 'was' in the past continuous.", 1),
    Q("Tenses", "medium", "short_answer", "Complete: By next year, he ___ finished school. (will have / will)", "will have", "The future perfect 'will have finished' describes completion before a future time.", 1),
    Q("Sentence construction", "medium", "short_answer", "Combine using 'because': It rained. The match was cancelled.", "The match was cancelled because it rained.", "Because introduces the reason for the cancellation.", 1),
    Q("Sentence construction", "medium", "short_answer", "Rewrite in the passive voice: The teacher marked the books.", "The books were marked by the teacher.", "The object becomes the subject and the verb becomes 'were marked'.", 1),
    Q("Sentence construction", "medium", "short_answer", "Rewrite in indirect speech: He said, 'I am tired.'", "He said that he was tired.", "Present tense shifts to past and the pronoun changes.", 1),
    Q("Sentence construction", "easy", "short_answer", "Arrange into a correct sentence: always / she / early / arrives", "She always arrives early.", "The adverb of frequency comes before the main verb.", 1),
    Q("Sentence construction", "easy", "short_answer", "Form a question from: She plays netball.", "Does she play netball?", "Use 'does' with the base verb for a present simple question.", 1),
    Q("Punctuation", "easy", "short_answer", "Punctuate correctly: where are you going", "Where are you going?", "Capitalise the first word and end with a question mark.", 1),
    Q("Punctuation", "easy", "short_answer", "Add the missing comma: I bought bread milk and eggs.", "I bought bread, milk and eggs.", "Commas separate items in a list.", 1),
    Q("Punctuation", "easy", "short_answer", "Rewrite using an apostrophe: the book of the boy", "the boy's book", "The possessive form of a singular noun adds 's.", 1),
    Q("Punctuation", "medium", "short_answer", "Punctuate the quotation: come here she said", "Come here, she said.", "The spoken words and the reporting clause are separated and punctuated.", 1),
    Q("Punctuation", "medium", "short_answer", "Use a colon correctly: You need three ingredients flour sugar and eggs.", "You need three ingredients: flour, sugar and eggs.", "A colon introduces the list; commas separate its items.", 1),
    Q("Vocabulary", "easy", "short_answer", "Give an antonym of 'scarce'.", "abundant", "Abundant (or plentiful) is opposite in meaning to scarce.", 1),
    Q("Vocabulary", "easy", "short_answer", "Give a synonym of 'rapid'.", "fast", "Fast (or quick) has a similar meaning to rapid.", 1),
    Q("Vocabulary", "medium", "short_answer", "What does 'benevolent' mean?", "kind", "Benevolent means kind, generous or well-meaning.", 1),
    Q("Vocabulary", "easy", "short_answer", "Give the word for a person who writes books.", "author", "An author writes books; a writer is also acceptable.", 1),
    Q("Vocabulary", "medium", "short_answer", "Choose the correct word: The medicine had no ___. (effect / affect)", "effect", "Effect is a noun meaning result; affect is usually a verb.", 1),
    Q("Reading comprehension", "easy", "short_answer", "Passage: Tariro walked to the community library every Saturday. The librarian, Mrs Moyo, saved her a seat near the window. Tariro read about volcanoes, weather and distant oceans. Although she had no computer at home, she kept a notebook of new words and tested herself each week. Where did Tariro go every Saturday?", "the community library", "The first sentence states that she walked to the community library every Saturday.", 1),
    Q("Reading comprehension", "easy", "short_answer", "Using the Tariro passage, who saved her a seat?", "Mrs Moyo", "The passage says the librarian, Mrs Moyo, saved her a seat.", 1),
    Q("Reading comprehension", "easy", "short_answer", "Using the Tariro passage, name three subjects she read about.", "volcanoes, weather and distant oceans", "The passage lists volcanoes, weather and distant oceans.", 1),
    Q("Reading comprehension", "medium", "short_answer", "Using the Tariro passage, why did she keep a notebook?", "to record new words and test herself", "The passage says she kept a notebook of new words and tested herself each week.", 1),
    Q("Reading comprehension", "medium", "short_answer", "Using the Tariro passage, what does her behaviour suggest about her attitude to learning?", "She is curious and disciplined.", "She chooses to study regularly and reviews new words without being told, showing curiosity and discipline.", 1),
    Q("Error correction", "easy", "short_answer", "Correct the sentence: She don't like mangoes.", "She doesn't like mangoes.", "Third-person singular present negative uses 'doesn't'.", 1),
    Q("Error correction", "easy", "short_answer", "Correct the sentence: The boys is playing.", "The boys are playing.", "The plural subject 'boys' takes 'are'.", 1),
    Q("Error correction", "easy", "short_answer", "Correct the sentence: He can sings well.", "He can sing well.", "A modal verb is followed by the base form.", 1),
    Q("Error correction", "medium", "short_answer", "Correct the sentence: I have saw that film.", "I have seen that film.", "The present perfect uses the past participle 'seen'.", 1),
    Q("Error correction", "easy", "short_answer", "Correct the sentence: Their going home.", "They're going home.", "They're is the contraction of 'they are'.", 1),
    Q("Summary writing", "medium", "short_answer", "Summarise the Tariro passage in one sentence.", "Tariro regularly studies at her local library, reading widely and reviewing new words despite having no computer at home.", "A good summary states the main idea without minor detail.", 3, [("Main idea included", 1), ("Concise", 1), ("Accurate and grammatical", 1)], method="human"),
    Q("Summary writing", "medium", "structured", "Passage: Many schools plant trees to provide shade and windbreaks. Trees also reduce soil erosion and improve air quality. However, young trees need watering and protection from animals. A school garden club can organise these tasks if pupils and staff share the work. Write a summary of no more than 50 words.", "A summary should state that schools plant trees for shade, windbreaks, erosion control and air quality, but young trees need watering and protection, which a school garden club can organise.", "A strong summary includes the benefits and the maintenance requirement, without copying sentences.", 10, [("Main benefits", 4), ("Maintenance requirement", 2), ("Concision", 2), ("Accurate grammar", 2)], method="human"),
    Q("Composition", "medium", "essay", "Write a narrative essay titled 'The day the rain came'. Your essay should have a clear beginning, conflict, climax and ending.", "A strong narrative should establish setting and characters, build a conflict, reach a climax and resolve it, using consistent tense and vivid but controlled language.", "Narrative writing is assessed by rubric, not exact wording.", 20, [("Content and plot", 6), ("Organisation", 4), ("Grammar", 4), ("Vocabulary", 3), ("Clarity", 3)], method="human"),
    Q("Composition", "medium", "essay", "Write an argumentative essay on whether secondary schools should ban mobile phones during lessons. Support your view with reasons and examples.", "A strong essay should state a clear position, give logically ordered reasons with examples, address a counterargument and reach a justified conclusion.", "Argumentative writing is assessed by rubric, not exact wording.", 20, [("Content and argument", 6), ("Organisation", 4), ("Grammar", 4), ("Vocabulary", 3), ("Clarity", 3)], method="human"),
    Q("Composition", "medium", "structured", "Write a formal letter to your school head thanking the school for organising a careers day and suggesting one improvement for next year.", "A strong formal letter should follow letter conventions, state the purpose, thank the school specifically, make one practical suggestion and close politely.", "Formal letters are assessed by rubric, not exact wording.", 20, [("Content and purpose", 6), ("Format and organisation", 4), ("Grammar and punctuation", 4), ("Vocabulary and tone", 3), ("Clarity", 3)], method="human"),
]

GEOGRAPHY = [
    Q("Physical geography", "easy", "short_answer", "What is erosion?", "the wearing away and removal of rock or soil by water, wind or ice", "Erosion is the wearing away and transport of material by natural agents such as water, wind or ice.", 2, [("Wearing away", 1), ("Transport or removal", 1)], method="reference_tokens", min_f1=0.45),
    Q("Physical geography", "easy", "short_answer", "Name the three main types of weathering.", "physical, chemical and biological", "Weathering is commonly grouped into physical (mechanical), chemical and biological processes.", 1),
    Q("Physical geography", "easy", "short_answer", "State the difference between weather and climate.", "Weather is the short-term condition of the atmosphere; climate is the long-term average pattern.", "Weather describes short-term atmospheric conditions; climate is the average pattern over many years.", 2, [("Weather short-term", 1), ("Climate long-term average", 1)], method="reference_tokens", min_f1=0.45),
    Q("Physical geography", "medium", "short_answer", "Explain what causes most earthquakes.", "movement of tectonic plates and the sudden release of built-up energy", "Earthquakes are mainly caused by movement along plate boundaries and the sudden release of stored energy.", 2, [("Plate movement", 1), ("Energy release", 1)], method="reference_tokens", min_f1=0.45),
    Q("Physical geography", "easy", "short_answer", "Name a fold mountain range in Africa.", "Atlas Mountains", "The Atlas Mountains in North Africa are a major fold mountain range.", 1),
    Q("Physical geography", "easy", "short_answer", "What is a delta?", "a low-lying area of deposited sediment at the mouth of a river", "A delta forms where a river deposits sediment as it enters a slower body of water.", 1, method="reference_tokens", min_f1=0.4),
    Q("Human geography", "easy", "short_answer", "Define population density.", "the number of people per unit area, usually per square kilometre", "Population density is the number of people living in a given area, commonly per square kilometre.", 1, method="reference_tokens", min_f1=0.45),
    Q("Human geography", "easy", "short_answer", "Give one example of a push factor in migration.", "drought", "Push factors such as drought, war or unemployment encourage people to leave an area. Other valid examples are accepted in review.", 1, method="human"),
    Q("Human geography", "easy", "short_answer", "Give one example of a pull factor in migration.", "employment opportunities", "Pull factors such as jobs, schools or safety attract people to an area. Other valid examples are accepted in review.", 1, method="human"),
    Q("Human geography", "easy", "short_answer", "What is urbanisation?", "the increase in the proportion of a population living in towns and cities", "Urbanisation is the growing share of people living in urban areas.", 1, method="reference_tokens", min_f1=0.45),
    Q("Human geography", "easy", "short_answer", "Name one service usually found in a central business district.", "banks", "Central business districts typically contain banks, shops, offices and administrative services.", 1, method="human"),
    Q("Weather and climate", "easy", "short_answer", "Name three elements of weather.", "temperature, rainfall and wind", "Temperature, rainfall, wind, humidity and air pressure are common weather elements.", 1),
    Q("Weather and climate", "medium", "short_answer", "Explain how relief rainfall forms.", "moist air is forced to rise over mountains, cools, condenses and falls as rain", "Relief rainfall occurs when moist air is forced over high land, cools and condenses.", 2, [("Air forced to rise", 1), ("Cooling, condensation and rain", 1)], method="reference_tokens", min_f1=0.45),
    Q("Weather and climate", "easy", "short_answer", "Which climate zone has very high temperatures and very low rainfall?", "hot desert", "Hot desert climates have high temperatures and low annual rainfall.", 1),
    Q("Weather and climate", "easy", "short_answer", "What is a drought?", "a prolonged period of abnormally low rainfall", "Drought is an extended period with much less rainfall than normal, causing water shortage.", 1, method="reference_tokens", min_f1=0.45),
    Q("Weather and climate", "medium", "short_answer", "Explain the greenhouse effect.", "atmospheric gases trap heat radiated from the Earth's surface", "Greenhouse gases absorb and re-emit outgoing heat, warming the lower atmosphere.", 2, [("Gases trap heat", 1), ("Warming effect", 1)], method="reference_tokens", min_f1=0.45),
    Q("Landforms", "easy", "short_answer", "What is a floodplain?", "the flat land beside a river that is covered with water during a flood", "A floodplain is low-lying land adjacent to a river that is periodically flooded.", 1, method="reference_tokens", min_f1=0.4),
    Q("Landforms", "easy", "short_answer", "Explain how a waterfall forms.", "a river flows over resistant rock and drops where softer rock has been eroded", "Waterfalls often form where a river crosses resistant rock; softer rock downstream is eroded more quickly.", 2, [("Resistant and soft rock", 1), ("Drop or erosion process", 1)], method="reference_tokens", min_f1=0.45),
    Q("Landforms", "easy", "short_answer", "Name one landform created by glacial erosion.", "cirque", "Cirques, arêtes, U-shaped valleys and hanging valleys are formed by glacial erosion.", 1, method="human"),
    Q("Landforms", "easy", "short_answer", "What is a plateau?", "an elevated area of relatively flat land", "A plateau is a raised, relatively flat upland area.", 1, method="reference_tokens", min_f1=0.45),
    Q("Landforms", "medium", "short_answer", "State the difference between a tributary and a distributary.", "A tributary flows into a main river; a distributary flows away from it.", "Tributaries join a main river, while distributaries branch away, often near a delta.", 2, [("Tributary flows in", 1), ("Distributary flows away", 1)], method="reference_tokens", min_f1=0.4),
    Q("Environmental processes", "easy", "short_answer", "Name two causes of soil erosion.", "deforestation and overgrazing", "Deforestation, overgrazing and poor farming methods expose soil to erosion.", 1),
    Q("Environmental processes", "easy", "short_answer", "State one effect of deforestation.", "loss of wildlife habitat", "Deforestation can cause habitat loss, soil erosion and changes to the water cycle.", 1, method="human"),
    Q("Environmental processes", "easy", "short_answer", "What is conservation?", "the careful management and protection of natural resources", "Conservation is the planned protection and sustainable management of the environment.", 1, method="reference_tokens", min_f1=0.45),
    Q("Environmental processes", "easy", "short_answer", "Name one renewable source of energy.", "solar energy", "Solar, wind, hydro and geothermal energy are renewable. Other valid examples are accepted in review.", 1, method="human"),
    Q("Environmental processes", "easy", "short_answer", "What is pollution?", "the introduction of harmful substances into the environment", "Pollution is the release of harmful substances or energy into the environment.", 1, method="reference_tokens", min_f1=0.45),
    Q("Population", "easy", "short_answer", "What does birth rate measure?", "the number of live births per 1,000 people per year", "Birth rate is usually expressed as live births per 1,000 of the population per year.", 1, method="reference_tokens", min_f1=0.45),
    Q("Population", "easy", "short_answer", "What does a population pyramid show?", "the age and sex structure of a population", "A population pyramid displays the distribution of males and females by age group.", 1, method="reference_tokens", min_f1=0.45),
    Q("Population", "medium", "short_answer", "Explain one effect of rapid population growth on services.", "pressure on schools and hospitals because demand rises faster than provision", "Rapid growth can strain education, health, housing and water services.", 2, [("Service named", 1), ("Pressure or demand explained", 1)], method="reference_tokens", min_f1=0.4),
    Q("Population", "easy", "short_answer", "What is migration?", "the movement of people from one place to another", "Migration is the movement of people between places, temporarily or permanently.", 1, method="reference_tokens", min_f1=0.45),
    Q("Settlement", "easy", "short_answer", "State one difference between a rural and an urban settlement.", "Rural areas are mainly countryside with dispersed homes; urban areas are towns and cities with dense buildings.", "Rural settlements are associated with countryside and primary activities; urban settlements are towns and cities.", 1, method="reference_tokens", min_f1=0.4),
    Q("Settlement", "easy", "short_answer", "What is a squatter settlement?", "an informal settlement built on land without legal permission", "Squatter settlements are unplanned, often unserviced housing on illegally occupied land.", 1, method="reference_tokens", min_f1=0.4),
    Q("Settlement", "easy", "short_answer", "Name one function of a town.", "market centre", "Towns may serve as market, industrial, administrative, transport or tourism centres.", 1, method="human"),
    Q("Settlement", "easy", "short_answer", "What is land use?", "the way land is used, for example for farming, housing or industry", "Land use describes the human purpose for which an area of land is used.", 1, method="reference_tokens", min_f1=0.45),
    Q("Agriculture", "easy", "short_answer", "State the difference between subsistence and commercial farming.", "Subsistence farming produces mainly for the farmer's own use; commercial farming produces mainly for sale.", "Subsistence farming is for family consumption; commercial farming is for profit and sale.", 2, [("Subsistence for own use", 1), ("Commercial for sale", 1)], method="reference_tokens", min_f1=0.4),
    Q("Agriculture", "easy", "short_answer", "Name one cash crop grown in Zimbabwe.", "tobacco", "Tobacco and cotton are major cash crops in Zimbabwe. Other valid examples are accepted in review.", 1, method="human"),
    Q("Agriculture", "easy", "short_answer", "What is irrigation?", "the artificial supply of water to farmland", "Irrigation supplies water to crops when rainfall is insufficient.", 1, method="reference_tokens", min_f1=0.45),
    Q("Agriculture", "easy", "short_answer", "State one effect of drought on farmers.", "crop failure", "Drought can cause crop failure, livestock deaths and loss of income.", 1, method="human"),
    Q("Natural resources", "easy", "short_answer", "What is a non-renewable resource?", "a resource that is used up faster than it can be replaced", "Non-renewable resources such as coal and minerals are finite.", 1, method="reference_tokens", min_f1=0.4),
    Q("Natural resources", "easy", "short_answer", "Name one mineral mined in Zimbabwe.", "gold", "Gold, platinum, lithium and nickel are mined in Zimbabwe. Other valid examples are accepted in review.", 1, method="human"),
    Q("Natural resources", "medium", "short_answer", "Explain what sustainable use of a resource means.", "using a resource so that it is not depleted and remains available for future generations", "Sustainable use balances present needs with the resource's capacity to renew or last.", 2, [("Present use", 1), ("Future availability", 1)], method="reference_tokens", min_f1=0.4),
    Q("Natural resources", "easy", "short_answer", "State one economic benefit of tourism.", "income and employment", "Tourism can generate foreign currency, jobs and income for local businesses.", 1, method="reference_tokens", min_f1=0.4),
    Q("Map skills", "medium", "calculation", "A map has a scale of 1:50,000. Two points are 6 cm apart on the map. Find the real distance in kilometres.", "3", "6 × 50,000 = 300,000 cm = 3 km.", 1, method="numeric"),
    Q("Map skills", "easy", "short_answer", "What do contour lines that are close together indicate?", "a steep slope", "Closely spaced contours show a rapid change in height.", 1, method="reference_tokens", min_f1=0.4),
    Q("Map skills", "easy", "short_answer", "What does a blue line on a topographic map usually represent?", "a river or other water feature", "Blue conventionally shows rivers, streams, lakes and other water bodies.", 1, method="reference_tokens", min_f1=0.4),
    Q("Map skills", "easy", "calculation", "What is the bearing of east?", "090", "Bearings are measured clockwise from north; east is 090°.", 1, method="numeric"),
    Q("Map skills", "medium", "short_answer", "A map scale is 1:25,000. State what 1 cm represents on the ground.", "250 metres", "1 cm × 25,000 = 25,000 cm = 250 m.", 1, method="reference_tokens", min_f1=0.4),
    Q("Map skills", "medium", "short_answer", "What is magnetic declination?", "the angle between magnetic north and true north", "Magnetic declination is the difference between the direction of magnetic north and true north.", 2, [("Angle or difference", 1), ("Magnetic versus true north", 1)], method="reference_tokens", min_f1=0.4),
    Q("Map skills", "easy", "short_answer", "What does a trigonometrical station show on a map?", "a surveyed point with a known height", "A trigonometrical station marks a precisely surveyed point, often a hilltop, with its height.", 1, method="reference_tokens", min_f1=0.4),
    Q("Map skills", "medium", "calculation", "A slope rises 100 m over a horizontal distance of 2 km. Express the gradient as a ratio in the form 1:n.", "1:20", "2 km = 2,000 m; gradient = 100:2,000 = 1:20.", 2, [("Same units", 1), ("Ratio simplified", 1)], method="human"),
]

HISTORY = [
    Q("Historical knowledge", "easy", "short_answer", "Who was the first Prime Minister of independent Zimbabwe in 1980?", "Robert Mugabe", "Robert Mugabe became Prime Minister when Zimbabwe gained independence in 1980.", 1),
    Q("Historical knowledge", "medium", "short_answer", "What was the Lancaster House Agreement of 1979?", "a negotiated settlement that produced Zimbabwe's independence constitution and transitional arrangements", "The Lancaster House Conference negotiated the transition to independence and a constitution.", 2, [("Negotiated settlement", 1), ("Independence constitution or transition", 1)], method="reference_tokens", min_f1=0.4),
    Q("Historical knowledge", "easy", "short_answer", "Name the two main liberation movements in Zimbabwe's independence struggle.", "ZANU and ZAPU", "ZANU and ZAPU were the principal liberation movements.", 1),
    Q("Historical knowledge", "medium", "short_answer", "What was the Mfecane?", "a period of widespread migration, conflict and state formation in southern Africa in the early nineteenth century", "The Mfecane refers to the upheavals and migrations associated with state-building in southern Africa.", 2, [("Migration or conflict", 1), ("Southern Africa or nineteenth century", 1)], method="reference_tokens", min_f1=0.4),
    Q("Historical knowledge", "easy", "short_answer", "Who founded the Ndebele kingdom in the area that became south-western Zimbabwe?", "Mzilikazi", "Mzilikazi led the Ndebele into the region and established their kingdom.", 1),
    Q("Historical knowledge", "medium", "short_answer", "What was the purpose of the Berlin Conference of 1884-1885?", "to regulate European colonial claims and partition much of Africa", "The conference set rules for European acquisition of African territory, accelerating partition.", 2, [("European claims or rules", 1), ("Partition of Africa", 1)], method="reference_tokens", min_f1=0.4),
    Q("Historical knowledge", "easy", "short_answer", "Who was Nelson Mandela?", "an anti-apartheid leader who became the first black president of South Africa", "Mandela led the struggle against apartheid and became South Africa's first black president in 1994.", 1, method="reference_tokens", min_f1=0.4),
    Q("Historical knowledge", "medium", "short_answer", "What was the Cold War?", "a prolonged political, ideological and military rivalry between the United States and the Soviet Union", "The Cold War was a global rivalry short of direct major war between the USA and USSR and their allies.", 2, [("US-Soviet rivalry", 1), ("Ideological or global dimension", 1)], method="reference_tokens", min_f1=0.4),
    Q("Chronology", "easy", "short_answer", "Arrange these events in order: 1890 Pioneer Column, 1965 UDI, 1980 independence.", "1890 Pioneer Column, 1965 UDI, 1980 independence", "The Pioneer Column arrived in 1890, UDI occurred in 1965 and independence came in 1980.", 1),
    Q("Chronology", "easy", "short_answer", "Which came first: the First World War or the Second World War?", "the First World War", "The First World War lasted from 1914 to 1918; the Second World War from 1939 to 1945.", 1),
    Q("Chronology", "easy", "calculation", "In which year did Rhodesia declare unilateral independence (UDI)?", "1965", "Ian Smith's government declared UDI on 11 November 1965.", 1, method="numeric"),
    Q("Chronology", "easy", "short_answer", "On what date did Zimbabwe gain independence?", "18 April 1980", "Zimbabwe became independent on 18 April 1980.", 1),
    Q("Chronology", "easy", "short_answer", "Which happened first: the Lancaster House Agreement or Zimbabwe's independence?", "the Lancaster House Agreement", "Lancaster House (1979) preceded independence (1980).", 1),
    Q("Causes and consequences", "medium", "short_answer", "State one cause of the First Chimurenga of 1896-1897.", "land dispossession and forced labour or taxation", "African grievances included land loss, forced labour, cattle seizure and taxation. Other valid causes are accepted in review.", 1, method="human"),
    Q("Causes and consequences", "medium", "short_answer", "State one consequence of the Berlin Conference for Africa.", "arbitrary colonial borders that divided or combined African communities", "European partition created boundaries that ignored African political and ethnic geography.", 1, method="reference_tokens", min_f1=0.4),
    Q("Causes and consequences", "medium", "short_answer", "State one cause of the Great Depression of the 1930s.", "the 1929 crash of the United States stock market and financial collapse", "The Wall Street crash, bank failures and falling demand contributed to the Depression.", 1, method="reference_tokens", min_f1=0.4),
    Q("Causes and consequences", "medium", "short_answer", "State one consequence of the First World War for African colonies.", "economic hardship and forced recruitment of African labour and soldiers", "African colonies experienced recruitment, requisitioning and economic disruption.", 1, method="human"),
    Q("Causes and consequences", "medium", "short_answer", "State one cause of the Mfecane.", "competition for land, trade and political control in southern Africa", "Historians debate the Mfecane's causes, including trade competition, drought and state expansion.", 1, method="human"),
    Q("Causes and consequences", "medium", "short_answer", "State one consequence of Rhodesia's UDI in 1965.", "international sanctions and increased isolation", "UDI led to sanctions, diplomatic isolation and armed conflict.", 1, method="reference_tokens", min_f1=0.4),
    Q("Causes and consequences", "medium", "short_answer", "State one cause of the 1994 genocide in Rwanda.", "political instability and ethnic polarisation exploited by extremists", "The genocide followed political crisis, ethnic propaganda and the assassination of the president. This is a sensitive topic requiring careful, factual treatment.", 1, method="human"),
    Q("Change and continuity", "medium", "short_answer", "State one change brought by colonial rule in Zimbabwe.", "the spread of a cash economy and wage labour", "Colonialism introduced new administration, railways, taxation and wage labour.", 1, method="human"),
    Q("Change and continuity", "medium", "short_answer", "State one continuity in rural African society during colonial rule.", "continued reliance on subsistence farming", "Many rural households continued subsistence agriculture and local authority structures.", 1, method="human"),
    Q("Change and continuity", "medium", "short_answer", "State one change in Zimbabwe after 1980.", "the expansion of majority-rule government and education", "Independence brought majority rule and expanded education and health provision.", 1, method="human"),
    Q("Change and continuity", "medium", "short_answer", "State one way communication changed between the nineteenth and twentieth centuries.", "the spread of telegraph, telephone and radio", "New technologies greatly increased the speed of long-distance communication.", 1, method="human"),
    Q("Change and continuity", "medium", "short_answer", "State one continuity in the use of cattle in southern African societies.", "cattle remained central to wealth, marriage payments and farming", "Cattle retained economic, social and ceremonial importance across the period.", 1, method="human"),
    Q("Historical interpretation", "medium", "short_answer", "Why do historians sometimes disagree about the past?", "they use different sources, ask different questions and interpret evidence differently", "Interpretation depends on available evidence, perspective and the questions asked.", 2, [("Different evidence", 1), ("Different interpretation or perspective", 1)], method="reference_tokens", min_f1=0.4),
    Q("Historical interpretation", "easy", "short_answer", "What is bias in a historical source?", "a one-sided or partial perspective that favours a particular view", "Bias is a slant that selects or presents evidence to support a particular position.", 1, method="reference_tokens", min_f1=0.4),
    Q("Historical interpretation", "easy", "short_answer", "State the difference between a primary and a secondary source.", "A primary source comes from the period studied; a secondary source interprets it later.", "Primary sources are contemporary evidence; secondary sources are later accounts or analyses.", 2, [("Primary contemporary", 1), ("Secondary later interpretation", 1)], method="reference_tokens", min_f1=0.4),
    Q("Historical interpretation", "medium", "short_answer", "Why are oral sources valuable to historians?", "they preserve memories, voices and experiences that written records may omit", "Oral history can recover perspectives missing from official documents, but needs corroboration.", 1, method="reference_tokens", min_f1=0.4),
    Q("Historical interpretation", "medium", "short_answer", "What does historical revisionism mean?", "the re-examination and reinterpretation of accepted history using new evidence or perspectives", "Revisionism challenges established accounts by re-reading evidence or asking new questions.", 1, method="reference_tokens", min_f1=0.4),
    Q("Source analysis", "medium", "short_answer", "Source: 'The hut tax forced many men to leave their villages to find wage work.' What does this source suggest?", "taxation created pressure for labour migration", "The source links a colonial tax to men seeking wage employment.", 2, [("Tax pressure", 1), ("Labour migration", 1)], method="reference_tokens", min_f1=0.4),
    Q("Source analysis", "easy", "short_answer", "Source: 'The railway reached Bulawayo in 1897.' What does this indicate about transport?", "rail transport was expanding into the interior", "The statement shows railway construction linking Bulawayo to wider transport networks.", 1, method="reference_tokens", min_f1=0.4),
    Q("Source analysis", "medium", "short_answer", "A 1965 newspaper describes sanctions as 'a heavy blow to Rhodesia'. Whose perspective might this represent?", "opponents of sanctions or the Rhodesian government and its supporters", "The wording presents sanctions negatively, suggesting a perspective opposed to them.", 1, method="human"),
    Q("Source analysis", "medium", "short_answer", "Source: 'The chief said the land had belonged to his people before the survey.' What grievance does this reveal?", "African resentment of land loss and colonial surveying", "The statement expresses a claim to prior ownership and distrust of colonial land measurement.", 2, [("Land loss", 1), ("Colonial survey or ownership dispute", 1)], method="reference_tokens", min_f1=0.4),
    Q("Source analysis", "medium", "short_answer", "Why should a historian check a government propaganda poster against other sources?", "it may be biased or selective, so corroboration is needed", "Propaganda aims to persuade and may omit or distort evidence.", 1, method="reference_tokens", min_f1=0.4),
    Q("Source analysis", "medium", "short_answer", "Two sources give different casualty figures for the same event. What should a historian do?", "compare their origins and purposes and seek corroborating evidence", "Conflicting figures require source evaluation and further evidence before a conclusion.", 1, method="reference_tokens", min_f1=0.4),
    Q("Source analysis", "easy", "short_answer", "Give one example of a primary source for studying a nineteenth-century African kingdom.", "oral traditions recorded from elders", "Oral traditions, archaeological remains and contemporary documents can be primary sources.", 1, method="human"),
    Q("Source analysis", "medium", "short_answer", "State one limitation of using a photograph as historical evidence.", "it may be staged, selected or lack context", "Photographs can be posed, cropped or unrepresentative without supporting information.", 1, method="reference_tokens", min_f1=0.4),
    Q("Structured explanations", "medium", "structured", "Explain two effects of colonial rule on Zimbabwean society.", "Colonial rule introduced wage labour, taxation and new administration, disrupted landholding and created racial inequalities in education and land ownership.", "A strong answer identifies two effects and explains each with evidence.", 4, [("Effect one explained", 2), ("Effect two explained", 2)], method="human"),
    Q("Structured explanations", "medium", "structured", "Explain why the Berlin Conference was important for African history.", "It set rules for European partition, accelerated conquest and created boundaries that ignored African societies.", "A strong answer explains both the process and its consequences.", 4, [("Partition rules", 2), ("Consequences for Africa", 2)], method="human"),
    Q("Structured explanations", "medium", "structured", "Explain one cause and one consequence of the Mfecane.", "Causes included competition for trade and land; consequences included migration, state formation and conflict.", "A strong answer links a debated cause to a specific consequence.", 4, [("Cause explained", 2), ("Consequence explained", 2)], method="human"),
    Q("Structured explanations", "medium", "structured", "Explain why international sanctions were imposed on Rhodesia after UDI.", "UDI was seen as an illegal rebellion against British authority and majority rule, so states imposed economic and diplomatic sanctions.", "A strong answer explains the illegality and the international response.", 4, [("Illegality or majority-rule issue", 2), ("Sanctions response", 2)], method="human"),
    Q("Structured explanations", "medium", "structured", "Explain how the Second World War affected African nationalism.", "African soldiers' experiences, wartime propaganda about freedom and economic change strengthened demands for self-rule.", "A strong answer connects wartime experience to postwar nationalist organisation.", 4, [("Wartime experience", 2), ("Nationalist consequence", 2)], method="human"),
    Q("Structured explanations", "medium", "structured", "Explain one continuity and one change in Zimbabwe between 1890 and 1980.", "Continuity: rural subsistence farming remained important. Change: colonial rule was replaced by majority-rule independence.", "A strong answer clearly distinguishes continuity from change and supports both.", 4, [("Continuity explained", 2), ("Change explained", 2)], method="human"),
    Q("Evidence-based answers", "medium", "short_answer", "Name two types of evidence a historian could use to study Great Zimbabwe.", "archaeology and oral traditions", "Archaeology, oral traditions, written records and artefacts can all be used, with limitations.", 1, method="human"),
    Q("Evidence-based answers", "medium", "short_answer", "Why are dates alone insufficient for a historical explanation?", "they show when something happened but not why or how it mattered", "Dates establish sequence but explanation requires causes, context and consequences.", 1, method="reference_tokens", min_f1=0.4),
    Q("Evidence-based answers", "medium", "short_answer", "Name two factors to consider when assessing a source's reliability.", "its origin and purpose", "Reliability depends on origin, purpose, audience, bias, corroboration and proximity to events.", 1, method="human"),
    Q("Evidence-based answers", "medium", "short_answer", "State one limitation of oral history.", "memory can change or be selective over time", "Oral testimony can be affected by memory, later influence and selective recall.", 1, method="reference_tokens", min_f1=0.4),
    Q("Evidence-based answers", "medium", "short_answer", "What makes a historical argument evidence-based?", "claims are supported with relevant sources that are evaluated and cited", "An evidence-based argument links claims to sources and assesses their strength.", 1, method="reference_tokens", min_f1=0.4),
    Q("Evidence-based answers", "medium", "short_answer", "Why should historians avoid claiming a single cause for a complex event?", "complex events usually have multiple interacting causes and consequences", "Single-cause explanations oversimplify events shaped by several factors.", 1, method="reference_tokens", min_f1=0.4),
]

CHEMISTRY = [
    Q("Atomic structure", "easy", "short_answer", "What does the proton number (atomic number) of an element represent?", "the number of protons in the nucleus of its atoms", "Atomic number is the proton count and determines the element's identity.", 1, method="reference_tokens", min_f1=0.4),
    Q("Atomic structure", "easy", "short_answer", "In a neutral atom, how does the number of electrons compare with the number of protons?", "they are equal", "Neutral atoms have equal numbers of protons and electrons.", 1),
    Q("Atomic structure", "medium", "short_answer", "What are isotopes?", "atoms of the same element with the same number of protons but different numbers of neutrons", "Isotopes have identical proton numbers but different mass numbers.", 2, [("Same protons or element", 1), ("Different neutrons", 1)], method="reference_tokens", min_f1=0.4),
    Q("Atomic structure", "easy", "short_answer", "Write the electron configuration of sodium (atomic number 11).", "2,8,1", "Sodium has 11 electrons: 2 in the first shell, 8 in the second and 1 in the third.", 1),
    Q("Atomic structure", "easy", "calculation", "An atom has 11 protons and 12 neutrons. What is its mass number?", "23", "Mass number = protons + neutrons = 11 + 12 = 23.", 1, method="numeric"),
    Q("Elements and compounds", "easy", "short_answer", "State the difference between an element and a compound.", "An element contains one type of atom; a compound contains two or more elements chemically combined.", "Elements are pure substances of one atom type; compounds are chemically bonded combinations.", 2, [("One atom type", 1), ("Chemically combined elements", 1)], method="reference_tokens", min_f1=0.4),
    Q("Elements and compounds", "easy", "short_answer", "Write the chemical symbol for iron.", "Fe", "The symbol for iron is Fe.", 1),
    Q("Elements and compounds", "easy", "short_answer", "Write the chemical formula of water.", "H2O", "A water molecule contains two hydrogen atoms and one oxygen atom.", 1),
    Q("Elements and compounds", "medium", "short_answer", "State the difference between a mixture and a compound.", "A mixture contains substances not chemically combined; a compound has elements chemically bonded.", "Mixtures can be separated by physical means and retain component properties; compounds cannot.", 2, [("Not chemically combined", 1), ("Chemically bonded", 1)], method="reference_tokens", min_f1=0.4),
    Q("Periodic table", "easy", "short_answer", "What is the name of Group 1 of the periodic table?", "alkali metals", "Group 1 elements (excluding hydrogen) are the alkali metals.", 1),
    Q("Periodic table", "easy", "short_answer", "What is the name of Group 7 of the periodic table?", "halogens", "Group 7 elements are the halogens.", 1),
    Q("Periodic table", "medium", "short_answer", "Why are noble gases unreactive?", "they have a full outer electron shell", "Full outer shells make noble gases stable and unlikely to gain or lose electrons.", 1, method="reference_tokens", min_f1=0.4),
    Q("Periodic table", "easy", "short_answer", "Which element is in Period 3, Group 2 of the periodic table?", "magnesium", "Period 3 Group 2 is magnesium.", 1),
    Q("Periodic table", "medium", "short_answer", "What happens to atomic radius across a period from left to right?", "it generally decreases", "Increasing nuclear charge pulls electrons closer, so atomic radius decreases across a period.", 1, method="reference_tokens", min_f1=0.4),
    Q("Chemical bonding", "easy", "short_answer", "Describe how an ionic bond forms.", "electrons are transferred from a metal atom to a non-metal atom, forming oppositely charged ions", "Ionic bonding involves electron transfer and electrostatic attraction between ions.", 2, [("Electron transfer", 1), ("Oppositely charged ions", 1)], method="reference_tokens", min_f1=0.4),
    Q("Chemical bonding", "easy", "short_answer", "Describe how a covalent bond forms.", "atoms share one or more pairs of electrons", "Covalent bonds form by sharing electron pairs between atoms.", 1, method="reference_tokens", min_f1=0.4),
    Q("Chemical bonding", "easy", "short_answer", "What type of bond is present in sodium chloride?", "ionic", "Sodium chloride is an ionic compound of Na+ and Cl- ions.", 1),
    Q("Chemical bonding", "medium", "short_answer", "Why does graphite conduct electricity?", "it has delocalised electrons between layers of carbon atoms", "Graphite's delocalised electrons are free to move and carry charge.", 1, method="reference_tokens", min_f1=0.4),
    Q("Chemical bonding", "easy", "short_answer", "What type of bond joins hydrogen and oxygen in a water molecule?", "covalent", "Water contains covalent bonds between hydrogen and oxygen atoms.", 1),
    Q("Formulae", "easy", "short_answer", "Write the formula of magnesium chloride.", "MgCl2", "Mg forms 2+ ions and Cl forms 1- ions, so two chloride ions balance one magnesium ion.", 1),
    Q("Formulae", "medium", "short_answer", "Write the formula of aluminium oxide.", "Al2O3", "Al3+ and O2- ions balance in the ratio 2:3.", 1),
    Q("Formulae", "medium", "short_answer", "Write the formula of calcium hydroxide.", "Ca(OH)2", "Ca2+ is balanced by two hydroxide ions.", 1),
    Q("Formulae", "easy", "short_answer", "Write the formula of sulfuric acid.", "H2SO4", "Sulfuric acid contains two hydrogen atoms, one sulfur and four oxygen atoms.", 1),
    Q("Formulae", "medium", "short_answer", "Write the formula of sodium carbonate.", "Na2CO3", "Two Na+ ions balance one carbonate ion.", 1),
    Q("Chemical equations", "medium", "short_answer", "Balance: H2 + O2 → H2O", "2H2 + O2 → 2H2O", "Two hydrogen molecules and one oxygen molecule produce two water molecules.", 1, method="human"),
    Q("Chemical equations", "easy", "short_answer", "Balance: C + O2 → CO2", "C + O2 → CO2", "The equation is already balanced: one carbon and two oxygen atoms on each side.", 1, method="human"),
    Q("Chemical equations", "medium", "short_answer", "Balance: CH4 + O2 → CO2 + H2O", "CH4 + 2O2 → CO2 + 2H2O", "Two oxygen molecules are needed to balance four hydrogen and four oxygen atoms.", 1, method="human"),
    Q("Chemical equations", "medium", "short_answer", "Balance: Na + Cl2 → NaCl", "2Na + Cl2 → 2NaCl", "Two sodium atoms are needed for one chlorine molecule.", 1, method="human"),
    Q("Chemical equations", "easy", "short_answer", "Write the word equation for zinc reacting with hydrochloric acid.", "zinc + hydrochloric acid → zinc chloride + hydrogen", "Zinc displaces hydrogen from hydrochloric acid, forming zinc chloride and hydrogen.", 1, method="reference_tokens", min_f1=0.4),
    Q("Chemical equations", "medium", "short_answer", "Write the balanced equation for magnesium burning in oxygen to form magnesium oxide.", "2Mg + O2 → 2MgO", "Two magnesium atoms react with one oxygen molecule to form two magnesium oxide units.", 1, method="human"),
    Q("Acids, bases and salts", "easy", "short_answer", "Is the pH of an acid below or above 7?", "below 7", "Acidic solutions have pH values below 7.", 1),
    Q("Acids, bases and salts", "easy", "short_answer", "What are the products of a neutralisation reaction between an acid and a base?", "a salt and water", "Acid plus base produces a salt and water.", 1),
    Q("Acids, bases and salts", "easy", "short_answer", "What colour does blue litmus turn in an acid?", "red", "Acids turn blue litmus red.", 1),
    Q("Acids, bases and salts", "easy", "short_answer", "Name the salt formed when hydrochloric acid reacts with sodium hydroxide.", "sodium chloride", "HCl + NaOH → NaCl + H2O.", 1),
    Q("Acids, bases and salts", "medium", "short_answer", "Name an amphoteric oxide.", "aluminium oxide", "Aluminium oxide and zinc oxide can react with both acids and bases.", 1, method="human"),
    Q("Chemical reactions", "easy", "short_answer", "What is an exothermic reaction?", "a reaction that releases heat to the surroundings", "Exothermic reactions transfer thermal energy to the surroundings.", 1, method="reference_tokens", min_f1=0.4),
    Q("Chemical reactions", "easy", "short_answer", "What does a catalyst do?", "it speeds up a reaction without being used up", "A catalyst provides an alternative pathway and remains chemically unchanged.", 1, method="reference_tokens", min_f1=0.4),
    Q("Chemical reactions", "easy", "short_answer", "What gas is needed for combustion?", "oxygen", "Combustion requires oxygen and a fuel.", 1),
    Q("Chemical reactions", "easy", "short_answer", "Name the two substances needed for iron to rust.", "oxygen and water", "Rusting requires both oxygen and water.", 1),
    Q("Chemical reactions", "medium", "short_answer", "Write the equation for the thermal decomposition of calcium carbonate.", "CaCO3 → CaO + CO2", "Heating calcium carbonate produces calcium oxide and carbon dioxide.", 1, method="human"),
    Q("Separation techniques", "easy", "short_answer", "Which technique separates an insoluble solid from a liquid?", "filtration", "Filtration traps the solid while the liquid passes through.", 1),
    Q("Separation techniques", "easy", "short_answer", "Which technique separates miscible liquids with different boiling points?", "fractional distillation", "Fractional distillation separates liquids by differences in boiling point.", 1),
    Q("Separation techniques", "easy", "short_answer", "Which technique separates coloured dyes in ink?", "chromatography", "Chromatography separates substances based on how far they travel in a solvent.", 1),
    Q("Separation techniques", "easy", "short_answer", "Which technique obtains salt from a salt solution?", "evaporation", "Evaporation removes the solvent and leaves the dissolved salt.", 1),
    Q("Separation techniques", "easy", "short_answer", "Which apparatus separates two immiscible liquids?", "a separating funnel", "A separating funnel allows immiscible liquids to settle and be drawn off separately.", 1),
    Q("Quantitative chemistry", "easy", "short_answer", "State the formula linking moles, mass and molar mass.", "moles = mass ÷ molar mass", "n = m/M relates amount in moles, mass and molar mass.", 1, method="reference_tokens", min_f1=0.5),
    Q("Quantitative chemistry", "easy", "calculation", "What is the molar mass of carbon dioxide, CO2? (C = 12, O = 16)", "44", "12 + 2 × 16 = 44 g/mol.", 1, method="numeric"),
    Q("Quantitative chemistry", "easy", "calculation", "How many moles are in 18 g of water? (H = 1, O = 16)", "1", "Molar mass of H2O = 18 g/mol; 18 ÷ 18 = 1 mol.", 1, method="numeric"),
    Q("Quantitative chemistry", "medium", "calculation", "A solution contains 0.5 mol of solute in 2 litres. Find its concentration in mol/L.", "0.25", "Concentration = moles ÷ volume = 0.5 ÷ 2 = 0.25 mol/L.", 1, method="numeric", tolerance=0.001),
    Q("Quantitative chemistry", "medium", "calculation", "Find the percentage by mass of oxygen in water, H2O. (H = 1, O = 16)", "88.9", "Mass of oxygen = 16; molar mass = 18; 16/18 × 100 = 88.9%.", 2, [("Correct masses", 1), ("Correct percentage", 1)], method="numeric", tolerance=0.2),
]

SUBJECTS = [
    {"slug": "mathematics", "name": "Mathematics", "code": "MATH", "questions": MATHEMATICS},
    {"slug": "english", "name": "English", "code": "ENG", "questions": ENGLISH},
    {"slug": "geography", "name": "Geography", "code": "GEO", "questions": GEOGRAPHY},
    {"slug": "history", "name": "History", "code": "HIST", "questions": HISTORY},
    {"slug": "chemistry", "name": "Chemistry", "code": "CHEM", "questions": CHEMISTRY},
]
DATASET_VERSION = "1.0.0"
PROVENANCE = ("Original question written for the Nexora five-subject evaluation, 2026-12-13. "
              "No ZIMSEC paper, textbook or third-party question bank was copied.")
SPLIT_ORDER = ("train", "dev", "test")
SPLIT_COUNTS = {"train": 30, "dev": 10, "test": 10}


def _question_digest(text: str) -> str:
    return hashlib.sha256(re.sub(r"\s+", " ", text.strip().lower()).encode("utf-8")).hexdigest()


def validate(subject, items):
    errors = []
    if len(items) != 50:
        errors.append(f"{subject['name']}: expected 50 questions, found {len(items)}")
    seen_q, seen_a = {}, {}
    for i, item in enumerate(items, 1):
        qd = _question_digest(item["question"])
        if qd in seen_q:
            errors.append(f"{subject['name']}: duplicate question at {i} and {seen_q[qd]}")
        seen_q[qd] = i
        ad = _question_digest(item["question"] + " || " + item["reference_answer"])
        if ad in seen_a:
            errors.append(f"{subject['name']}: duplicate question-and-answer pair at {i} and {seen_a[ad]}")
        seen_a[ad] = i
        if not item["topic"] or not item["difficulty"] or not item["question_type"]:
            errors.append(f"{subject['name']}: missing metadata at item {i}")
        if not item["rubric"] or sum(r["marks"] for r in item["rubric"]) != item["max_marks"]:
            errors.append(f"{subject['name']}: rubric mismatch at item {i}")
        if item["evaluation"].get("method") not in {
            "normalized_match", "numeric", "contains", "reference_tokens", "human", "none"}:
            errors.append(f"{subject['name']}: unsupported method at item {i}")
    if errors:
        raise SystemExit("Validation failed:\n- " + "\n- ".join(errors))


def canonical_hash(rows):
    """Hash the payload the API reports as dataset_sha256 (stored record shape).

    Source rows are flattened for readability; the stored record nests the question under
    ``input``, keeps only the answer under ``reference``, and moves the remaining fields
    (including explanation and rubric) into ``metadata``.
    """
    payload = []
    for r in sorted(rows, key=lambda x: x["id"]):
        meta = {k: v for k, v in r.items() if k not in ("id", "question", "reference_answer", "split")}
        payload.append({
            "id": r["id"],
            "input": {"question": r["question"]},
            "reference": {"answer": r["reference_answer"]},
            "metadata": meta,
            "split": r["split"],
        })
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def build_subject(subject):
    items = subject["questions"]
    validate(subject, items)
    order = list(range(len(items)))
    random.Random(SPLIT_SEED + sum(ord(c) for c in subject["slug"])).shuffle(order)
    splits = {}
    pos = 0
    for split in SPLIT_ORDER:
        for idx in order[pos:pos + SPLIT_COUNTS[split]]:
            splits[idx] = split
        pos += SPLIT_COUNTS[split]
    rows = []
    for i, item in enumerate(items, 1):
        qid = f"{subject['code']}-{i:03d}"
        rows.append({
            "id": qid,
            "subject": subject["name"],
            "question": item["question"],
            "reference_answer": item["reference_answer"],
            "reference_explanation": item["reference_explanation"],
            "topic": item["topic"],
            "difficulty": item["difficulty"],
            "question_type": item["question_type"],
            "max_marks": item["max_marks"],
            "rubric": item["rubric"],
            "evaluation": item["evaluation"],
            "provenance": PROVENANCE,
            "verification_status": "automatically_checked",
            "review_status": "pending_human_review",
            "verification_note": "Automatically checked for structure only; educational accuracy and rubric alignment await independent human review.",
            "dataset_version": DATASET_VERSION,
            "split": splits[i - 1],
        })
    rows.sort(key=lambda r: r["id"])
    card = {
        "subject": subject["name"],
        "subject_code": subject["code"],
        "dataset_version": DATASET_VERSION,
        "question_count": len(rows),
        "split_seed": SPLIT_SEED,
        "split_counts": dict(Counter(r["split"] for r in rows)),
        "difficulty_counts": dict(Counter(r["difficulty"] for r in rows)),
        "topic_counts": dict(Counter(r["topic"] for r in rows)),
        "method_counts": dict(Counter(r["evaluation"]["method"] for r in rows)),
        "verification_status_counts": dict(Counter(r["verification_status"] for r in rows)),
        "review_status_counts": dict(Counter(r["review_status"] for r in rows)),
        "source_rows_sha256": hashlib.sha256(
            json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest(),
        "canonical_dataset_sha256": canonical_hash(rows),
        "provenance": PROVENANCE,
        "approval_policy": "Freeze is blocked while any record has verification_status other than 'approved'.",
    }
    out_dir = OUT / subject["slug"]
    out_dir.mkdir(parents=True, exist_ok=True)
    qpath = out_dir / f"questions.v{DATASET_VERSION}.json"
    qpath.write_text(json.dumps(rows, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (out_dir / "card.json").write_text(json.dumps(card, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return card


def main():
    cards = [build_subject(s) for s in SUBJECTS]
    total = sum(c["question_count"] for c in cards)
    summary = {
        "dataset_version": DATASET_VERSION,
        "subjects": cards,
        "total_questions": total,
        "status": "PENDING HUMAN REVIEW - not approved for benchmarking",
        "note": "Structural checks only. No claim of independent educational verification is made.",
    }
    (OUT / "manifest.json").write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for c in cards:
        print(f"{c['subject']:12s} {c['question_count']:2d} questions  splits={c['split_counts']}  "
              f"canonical_sha256={c['canonical_dataset_sha256'][:16]}...")
    print(f"Total: {total} questions. All records pending human review.")


if __name__ == "__main__":
    main()
