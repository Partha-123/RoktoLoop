import pabitro from "../assets/team/pabitro.jpg";
import prachurjo from "../assets/team/prachurjo.jpg";
import partha from "../assets/team/partha.jpg";

export type SocialKind = "github" | "linkedin" | "email" | "instagram";
export interface TeamMember {
  name: string;
  photo: string;
  /** i18n keys: the same academic details, in Bangla and English. */
  university: string;
  degree: string;
  /** Leave a value empty and its icon is hidden. */
  socialLinks: Record<SocialKind, string>;
}

/** To change a photo, replace the square JPEG in src/assets/team/ (400 x 400, face centred). */
const academic = { university: "about.university", degree: "about.degree" };

export const TEAM: TeamMember[] = [
  {
    name: "Pabitro Chandra Shill", photo: pabitro, ...academic,
    socialLinks: {
      github: "https://github.com/Pabitro66",
      linkedin: "https://www.linkedin.com/in/pabitro-cs",
      email: "pabitroshil99@gmail.com",
      instagram: "https://www.instagram.com/___pabitroo___",
    },
  },
  {
    name: "Prachurjo Sarker Kabbya", photo: prachurjo, ...academic,
    socialLinks: {
      github: "https://github.com/Itz-kabbyo",
      linkedin: "https://www.linkedin.com/in/prachurjosarker-kabbyo-23b322298",
      email: "Kprachurjosarker@gmail.com",
      instagram: "https://www.instagram.com/cool_kabbyo_",
    },
  },
  {
    name: "Partha Chandra Sarker", photo: partha, ...academic,
    socialLinks: {
      github: "https://github.com/Partha-123",
      linkedin: "https://www.linkedin.com/in/partha-chandra-sarker-a70b11305",
      email: "parthachandrasarker38@gmail.com",
      instagram: "https://www.instagram.com/partha_chandra_sarker",
    },
  },
];
