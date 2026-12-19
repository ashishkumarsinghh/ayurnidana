export interface User {
  id: number;
  username: string;
  email: string;
  full_name: string;
  age: number;
  gender: "Male" | "Female" | "Other";
}

export interface HistoryEntry {
  id: number;
  primary_condition: string;
  sanskrit_name: string;
  created_at: string;
  case_sheet_md: string;
}

export interface Consultation {
  patient?: { name: string; age: number; gender: string; comorbidities: string };
  symptoms: Record<string, string>;
  diagnosis: {
    primary_condition: string;
    sanskrit_name: string;
    doshic_subtype: string;
    clinical_reasoning: string;
  };
  dosha_pct: { Vata: number; Pitta: number; Kapha: number };
  ama_status: string;
  agni: string;
  koshtha: string;
  treatment: {
    deepana_pachana_protocol: string[];
    red_flag_warnings: string[];
    follow_up_recommendation: string;
    rasayana_recovery_plan: string[];
    panchakarma_guidance: {
      eligible: boolean;
      recommended_therapy: string;
      reasoning: string;
      purvakarma: string[];
    };
    shamana_formulations: {
      name: string;
      category: string;
      classical_indication: string;
      duration_weeks: number;
      dosage: string;
      anupana_vehicle: string;
      aushadha_sevana_kala: string;
    }[];
    dietary_and_lifestyle_regimen: {
      apathya_ahara_unwholesome_diet: string[];
      apathya_vihara_contraindicated_habits: string[];
      pathya_ahara_wholesome_diet: string[];
      pathya_vihara_recommended_lifestyle: string[];
      viruddha_ahara_warnings: string[];
    };
  };
}
