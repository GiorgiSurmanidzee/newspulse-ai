"""Zero-shot category classifier over sentence embeddings.

Each category is described by a handful of short prototype phrases in English and
Georgian. An article is assigned the category whose prototype centroid is most
similar (cosine) to the article embedding. Cheap (one matrix multiply), deterministic,
and language-agnostic thanks to the multilingual embedding space.
"""

import numpy as np

from app.ai.embeddings import Embedder, normalize

PROTOTYPES: dict[str, list[str]] = {
    "politics": [
        "Georgian politics, parliament, political parties and the government",
        "opposition party leader statement about the ruling party Georgian Dream",
        "elections, protests and political crisis in Georgia",
        "საქართველოს პოლიტიკა, პარლამენტი, პარტიები და მთავრობა",
        "ოპოზიციის ლიდერის განცხადება ქართული ოცნების შესახებ",
    ],
    "economy": [
        "economic growth, GDP, inflation and the national budget",
        "official statistics on trade, exports, imports and consumer prices",
        "ეკონომიკური ზრდა, მშპ, ინფლაცია და ბიუჯეტი",
        "საქსტატის მონაცემები ექსპორტის, იმპორტისა და ფასების შესახებ",
    ],
    "business": [
        "company news, corporate deals, investments and new products",
        "a business expands production, opens a factory or enters a new market",
        "real estate developers and the property market",
        "კომპანია აფართოებს წარმოებას და ახალ ბაზარზე გადის",
        "ბიზნესი, ინვესტიციები და ახალი პროდუქტები",
    ],
    "finance": [
        "banks, loans, interest rates, the lari exchange rate and the national bank",
        "stock markets, shares, bonds and cryptocurrency prices",
        "ბანკები, სესხები, საპროცენტო განაკვეთი და ლარის კურსი",
        "აქციები, საფონდო ბირჟა და კრიპტოვალუტა",
    ],
    "technology": [
        "technology, artificial intelligence, software, startups and IT companies",
        "smartphones, internet, cybersecurity and digital innovation",
        "ტექნოლოგიები, ხელოვნური ინტელექტი და სტარტაპები",
        "ინტერნეტი, კიბერუსაფრთხოება და ციფრული ინოვაცია",
    ],
    "society": [
        "social issues, education, transport, city life and public services",
        "accidents, weather, infrastructure and everyday life in Tbilisi",
        "საზოგადოება, განათლება, ტრანსპორტი და ქალაქის ცხოვრება",
        "უბედური შემთხვევა, ამინდი და ინფრასტრუქტურა",
    ],
    "world": [
        "international news from Europe, the United States, Russia, Ukraine and the Middle East",
        "foreign governments, war, diplomacy and world leaders",
        "საერთაშორისო ამბები ევროპიდან, აშშ-დან, რუსეთიდან და უკრაინიდან",
        "ომი, დიპლომატია და მსოფლიო ლიდერები",
    ],
    "law": [
        "court ruling, trial, prosecutor's office and criminal investigation",
        "police arrested a suspect, crime and the Ministry of Internal Affairs",
        "სასამართლო, პროკურატურა და გამოძიება",
        "პოლიციამ ბრალდებული დააკავა, დანაშაული და შსს",
    ],
    "health": [
        "healthcare, hospitals, doctors, diseases and public health",
        "ჯანდაცვა, საავადმყოფოები, ექიმები და დაავადებები",
    ],
    "energy": [
        "energy sector, electricity, hydropower plants, oil and gas",
        "ენერგეტიკა, ელექტროენერგია, ჰესები, ნავთობი და გაზი",
    ],
    "sports": [
        "sports, football, rugby, athletes and championships",
        "სპორტი, ფეხბურთი, რაგბი და ჩემპიონატი",
    ],
    "culture": [
        "culture, art, music, cinema, theatre, books and heritage",
        "კულტურა, ხელოვნება, მუსიკა, კინო და თეატრი",
    ],
}


class PrototypeClassifier:
    def __init__(self, embedder: Embedder) -> None:
        self.labels = list(PROTOTYPES)
        centroids = []
        for label in self.labels:
            vecs = np.array(embedder.embed_passages(PROTOTYPES[label]))
            centroids.append(normalize(vecs.mean(axis=0)))
        self._centroids = np.vstack(centroids)

    def classify(self, embedding: list[float]) -> tuple[str, float]:
        """Return (label, confidence). Confidence = softmax probability of the best label."""
        sims = self._centroids @ np.asarray(embedding)
        logits = sims * 20.0  # temperature: sharpen cosine similarities
        probs = np.exp(logits - logits.max())
        probs /= probs.sum()
        best = int(np.argmax(probs))
        return self.labels[best], round(float(probs[best]), 3)
