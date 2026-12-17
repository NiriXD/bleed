//! Static catalogue of all 50 Windows tweaks, categories and presets.
//! The data is generated from the v1.1 catalogue and embedded at compile time
//! so the shipped binary needs no external JSON files.

use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::BTreeMap;
use std::sync::OnceLock;

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Category {
    pub id: String,
    pub name: String,
    pub domain: String,
    pub color: String,
    pub blurb: String,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Tweak {
    pub id: String,
    pub title: String,
    pub category: String,
    pub category_name: String,
    pub impact: String,
    pub risk: String,
    pub risk_tier: String,
    pub is_pro: bool,
    pub is_safe: bool,
    pub one_shot: bool,
    pub reboot: bool,
    pub admin: bool,
    pub tags: Vec<String>,
    pub plain_description: String,
    pub benefit: String,
    pub note: String,
    pub registry_diff: Vec<String>,
    pub apply: Vec<Value>,
    pub revert: Vec<Value>,
    pub detect: Option<Value>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct Preset {
    pub name: String,
    pub description: String,
    pub ids: Vec<String>,
}

#[derive(Clone, Debug, Serialize, Deserialize)]
pub struct CatalogFile {
    pub version: String,
    pub categories: Vec<Category>,
    pub safe_ids: Vec<String>,
    pub presets: BTreeMap<String, Preset>,
    pub tweaks: Vec<Tweak>,
}

static CATALOG: OnceLock<CatalogFile> = OnceLock::new();

pub fn catalog() -> &'static CatalogFile {
    CATALOG.get_or_init(|| {
        serde_json::from_str::<CatalogFile>(include_str!("tweaks_data.json"))
            .expect("embedded tweak catalogue is valid JSON")
    })
}

pub fn tweak_by_id(id: &str) -> Option<&'static Tweak> {
    catalog().tweaks.iter().find(|t| t.id == id)
}
