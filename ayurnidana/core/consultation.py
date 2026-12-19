"""Application service for the web intake; independent of HTTP and persistence."""
from .models import AmaStatus, AgniType, KoshthaType, DashavidhaPariksha
from .dosha_engine import DoshaEngine
from .nidana_engine import NidanaEngine
from .chikitsa_engine import ChikitsaEngine


def evaluate_consultation(req):
    symptoms = dict(req.symptoms)
    for symptom in (
        {"white": "tongue_pale_thick_white_coating", "red": "tongue_red_yellow_coating", "dry": "tongue_dry_rough_cracked"}.get(req.tongue),
        {"hard": "constipation_hard_stools", "loose": "loose_stools_diarrhea", "sticky": "sticky_foul_smelling_stools"}.get(req.stool),
        {"intense": "intense_sharp_hunger", "irregular": "irregular_appetite", "weak": "slow_sluggish_digestion"}.get(req.hunger),
    ):
        if symptom:
            symptoms.setdefault(symptom, "constant")
    if not symptoms:
        raise ValueError("No recognized symptoms. Add more detail before generating an assessment.")
    tongue_str = {"clean": "Clean — healthy pink, no coating", "white": "Thick white coating (Ama / Kapha)", "red": "Red, yellow, or inflamed (Pitta)", "dry": "Dry, rough, or cracked (Vata)"}.get(req.tongue, "Clean")
    stool_str = {"normal": "Normal, regular, easy to pass", "hard": "Hard, dry, pebble-like", "loose": "Loose, watery, urgent", "sticky": "Sticky, heavy, foul-smelling"}.get(req.stool, "Normal")
    hunger_str = {"normal": "Normal and steady", "intense": "Intense & sharp", "irregular": "Irregular", "weak": "Weak / sluggish"}.get(req.hunger, "Normal")

    dosha_pct, vikriti = DoshaEngine.calculate_vikriti(symptoms)
    ama_status, ama_reasons = DoshaEngine.assess_ama(symptoms, tongue_str)
    dhatus, srotas = DoshaEngine.determine_dhatu_and_srotas(symptoms)

    if "sharp" in hunger_str.lower() or "intense" in hunger_str.lower(): agni = AgniType.TIKSHNAGNI
    elif "weak" in hunger_str.lower() or ama_status == AmaStatus.SAMA: agni = AgniType.MANDAGNI
    elif "irregular" in hunger_str.lower(): agni = AgniType.VISHAMAGNI
    else: agni = AgniType.SAMAGNI

    if "hard" in stool_str.lower(): koshtha = KoshthaType.KRURA
    elif "loose" in stool_str.lower(): koshtha = KoshthaType.MRIDU
    else: koshtha = KoshthaType.MADHYAMA

    dx = NidanaEngine.diagnose(symptoms, vikriti, ama_status, agni, koshtha, dhatus, srotas, req.age, req.comorbidities)
    dasha = DashavidhaPariksha(prakriti="Not assessed", vikriti=vikriti, sara_tissue_excellence="Madhyama", samhanana_compactness="Madhyama", sattva_mental_strength="Madhyama", ahara_shakti_digestive_power=hunger_str, vyayama_shakti_physical_stamina="Madhyama", vaya_age_stage="Balyavastha" if req.age < 20 else ("Madhyamavastha" if req.age < 60 else "Vriddhavastha"))
    
    tx = ChikitsaEngine.generate_plan(dx, dasha, req.age, req.comorbidities, "Current Season")

    # The short web intake does not establish constitutional strength for procedures.
    tx.panchakarma_guidance.eligible = False
    tx.panchakarma_guidance.reasoning = "An in-person assessment of patient strength and contraindications is required."
    return {
        "symptoms": symptoms,
        "patient": {"name": req.patient_name, "age": req.age, "gender": req.gender, "comorbidities": req.comorbidities},
        "diagnosis": dx.model_dump(mode="json"),
        "treatment": tx.model_dump(mode="json"),
        "dosha_pct": dosha_pct,
        "ama_status": ama_status.value if hasattr(ama_status, 'value') else str(ama_status),
        "agni": agni.value if hasattr(agni, 'value') else str(agni),
        "koshtha": koshtha.value if hasattr(koshtha, 'value') else str(koshtha)
    }

