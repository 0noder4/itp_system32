import * as z from "zod";
import {
  CARPET_COLOR_CODE_SETS,
} from "@/lib/carpetCatalog";

export const stage1Schema = z.object({
  basic_data: z.object({
    full_name: z.string().min(1, "Full name is required").max(255, "Full name must be 255 characters or less"),
    nip: z.string().min(1, "NIP is required").max(20, "NIP must be 20 characters or less"),
  }),
  address: z.object({
    street: z.string().min(1, "Street is required").max(255, "Street must be 255 characters or less"),
    home_number: z.string().max(10, "Home number must be 10 characters or less"),
    apt_number: z.string().max(10, "Apartment number must be 10 characters or less"),
    city: z.string().min(1, "City is required").max(100, "City must be 100 characters or less"),
    country: z.string().min(1, "Country is required").max(100, "Country must be 100 characters or less"),
    postal_code: z.string().min(1, "Postal code is required").max(20, "Postal code must be 20 characters or less"),
  }),
  terms_accepted: z.boolean().optional(),
});

export function createStage2Schema(options?: { requiresCarpet?: boolean }) {
  const requiresCarpet = options?.requiresCarpet ?? false;

  return z.object({
    stand_details: z
      .object({
        stand_type: z.enum(["provided_stand", "self_construction"], {
          message: "Stand type is required",
        }),
        el_power_acknowledged: z.boolean().refine((val) => val === true, {
          message: "Acknowledgement of electrical power in stage 2 is required",
        }),
        sc_details: z.string().max(255, "Description must be 255 characters or less").optional(),
        name_sign_text: z.string().max(255, "Name sign text must be 255 characters or less").optional(),
        logo_sign_file: z.any().optional(), // File upload
        fire_cert: z.any().optional(), // File upload
        stand_visualization: z.any().optional(), // File upload
        brought_equipment: z.string().max(2000).optional(),
        carpet_choice: z.enum(["rips", "welur"]).nullable().optional(),
        carpet_color: z.string().max(10).optional(),
      })
      .superRefine((data, ctx) => {
        // If provided_stand is selected, name_sign_text is required (logo_sign_file is optional)
        if (data.stand_type === "provided_stand") {
          if (
            !data.name_sign_text ||
            (typeof data.name_sign_text === "string" &&
              data.name_sign_text.trim() === "")
          ) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: "Name sign text is required for provided stand",
              path: ["name_sign_text"],
            });
          }
        }
        // If self_construction is selected, dimensions and stand_visualization are required
        // (fire_cert is optional at submit — deadline enforced separately)
        if (data.stand_type === "self_construction") {
          const sc = typeof data.sc_details === "string" ? data.sc_details.trim() : "";
          const dimsMatch = sc.match(
            /^([\d]+(?:[.,]\d+)?)x([\d]+(?:[.,]\d+)?)x([\d]+(?:[.,]\d+)?)m$/i
          );
          if (!dimsMatch || !dimsMatch[1] || !dimsMatch[2] || !dimsMatch[3]) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: "Construction dimensions are required for self construction",
              path: ["sc_details"],
            });
          }
          const hasVisualization =
            data.stand_visualization &&
            (data.stand_visualization instanceof File ||
              typeof data.stand_visualization === "string");
          if (!hasVisualization) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: "Stand visualization is required for self construction",
              path: ["stand_visualization"],
            });
          }
        }

        if (requiresCarpet) {
          const choice = data.carpet_choice;
          const color = (data.carpet_color || "").trim();
          if (choice !== "rips" && choice !== "welur") {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: "Carpet selection is required",
              path: ["carpet_choice"],
            });
          } else {
            const allowed = CARPET_COLOR_CODE_SETS[choice];
            if (!color || !allowed.has(color)) {
              ctx.addIssue({
                code: z.ZodIssueCode.custom,
                message: "Carpet color is required",
                path: ["carpet_color"],
              });
            }
          }
        }
      }),
    equipment_selections: z
      .array(
        z.object({
          equipment_item: z.number(),
          quantity: z
            .number()
            .min(0, "Quantity must be 0 or greater")
            .max(50, "Quantity must be 50 or less"),
          mount_type: z.enum(["stand", "wall"]).nullable().optional(),
        })
      )
      .optional(),
  });
}

export const stage2Schema = createStage2Schema();

export const stage3Schema = z
  .object({
    workshop: z.boolean({
      message: "Choose whether you will conduct a workshop",
    }),
    title: z.string().optional(),
    description: z.string().optional(),
    preferred_day: z.enum(["day1", "day2", ""]).optional(),
    preferred_time: z.string().optional(),
    skills: z.string().optional(),
    study_majors: z.string().optional(),
    room_projector: z.boolean().optional(),
    room_hdmi: z.boolean().optional(),
    room_other: z.string().optional(),
    contact_phone: z.string().optional(),
    contact_phone_same_as_facilitator: z.boolean().optional(),
    notes: z.string().optional(),
    facilitators: z
      .array(
        z.object({
          name: z.string(),
          surname: z.string(),
          phone_number: z.string(),
          description: z.string().optional(),
        })
      )
      .optional(),
  })
  .superRefine((data, ctx) => {
    if (data.workshop !== true) return;

    const phoneRegex =
      /^[\+]?[(]?[0-9]{1,4}[)]?[-\s\.]?[(]?[0-9]{1,4}[)]?[-\s\.]?[0-9]{1,9}$/;

    const requireText = (value: string | undefined, path: string) => {
      if (!(value || "").trim()) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "This field is required",
          path: [path],
        });
      }
    };

    requireText(data.title, "title");
    requireText(data.description, "description");
    requireText(data.skills, "skills");
    requireText(data.study_majors, "study_majors");

    if (data.preferred_day !== "day1" && data.preferred_day !== "day2") {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Select a preferred fair day",
        path: ["preferred_day"],
      });
    }

    if (!(data.preferred_time || "").trim()) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "This field is required",
        path: ["preferred_time"],
      });
    }

    const facilitators = data.facilitators || [];
    if (facilitators.length === 0) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Add at least one workshop facilitator",
        path: ["facilitators"],
      });
    } else {
      facilitators.forEach((fac, index) => {
        if (!fac.name.trim()) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "This field is required",
            path: ["facilitators", index, "name"],
          });
        }
        if (!fac.surname.trim()) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "This field is required",
            path: ["facilitators", index, "surname"],
          });
        }
        const phone = (fac.phone_number || "").trim();
        if (!phone) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Phone number is required",
            path: ["facilitators", index, "phone_number"],
          });
        } else if (!phoneRegex.test(phone)) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Please enter a valid phone number.",
            path: ["facilitators", index, "phone_number"],
          });
        } else {
          const digitCount = (phone.match(/\d/g) || []).length;
          if (digitCount < 7 || digitCount > 15) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: "Phone number must contain between 7 and 15 digits.",
              path: ["facilitators", index, "phone_number"],
            });
          }
        }
      });
    }

    if (data.contact_phone_same_as_facilitator) {
      const contact = (data.contact_phone || "").trim();
      if (!contact) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Select at least one facilitator phone number.",
          path: ["contact_phone_same_as_facilitator"],
        });
      } else {
        const parts = contact
          .split(",")
          .map((p) => p.trim())
          .filter(Boolean);
        if (parts.length === 0) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Select at least one facilitator phone number.",
            path: ["contact_phone_same_as_facilitator"],
          });
        } else {
          for (const part of parts) {
            if (!phoneRegex.test(part)) {
              ctx.addIssue({
                code: z.ZodIssueCode.custom,
                message: "Please enter a valid phone number.",
                path: ["contact_phone"],
              });
              break;
            }
            const digitCount = (part.match(/\d/g) || []).length;
            if (digitCount < 7 || digitCount > 15) {
              ctx.addIssue({
                code: z.ZodIssueCode.custom,
                message: "Phone number must contain between 7 and 15 digits.",
                path: ["contact_phone"],
              });
              break;
            }
          }
        }
      }
    } else {
      const contact = (data.contact_phone || "").trim();
      if (!contact) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "This field is required",
          path: ["contact_phone"],
        });
      } else if (!phoneRegex.test(contact)) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Please enter a valid phone number.",
          path: ["contact_phone"],
        });
      } else {
        const digitCount = (contact.match(/\d/g) || []).length;
        if (digitCount < 7 || digitCount > 15) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Phone number must contain between 7 and 15 digits.",
            path: ["contact_phone"],
          });
        }
      }
    }
  });

/** Max combined length of description + benefits + requirements (print A4 fit). */
export const JOBWALL_BODY_MAX_CHARS = 2000;

/** Max length of company catalogue description (print catalogue fit). */
export const CATALOGUE_DESCR_MAX_CHARS = 1700;

export const CATALOGUE_LOGO_MAX_MB = 10;
export const CATALOGUE_LOGO_MAX_BYTES = CATALOGUE_LOGO_MAX_MB * 1024 * 1024;
export const CATALOGUE_LOGO_ALLOWED_EXTENSIONS = [
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".svg",
] as const;
export const CATALOGUE_LOGO_ACCEPT =
  ".png,.jpg,.jpeg,.webp,.svg,image/png,image/jpeg,image/webp,image/svg+xml";

export function validateCatalogueLogoFile(
  file: File
): "format" | "size" | null {
  const extMatch = file.name.toLowerCase().match(/\.[^.]+$/);
  const ext = extMatch ? extMatch[0] : "";
  if (
    !CATALOGUE_LOGO_ALLOWED_EXTENSIONS.includes(
      ext as (typeof CATALOGUE_LOGO_ALLOWED_EXTENSIONS)[number]
    )
  ) {
    return "format";
  }
  if (file.size > CATALOGUE_LOGO_MAX_BYTES) {
    return "size";
  }
  return null;
}

export const stage4Schema = z.object({
  jobwalls: z
    .array(
      z
        .object({
          name: z.string().min(1, "Position name is required"),
          form: z.enum(["s", "z", "h", "k", "m"], {
            message: "Work form is required",
          }),
          workload: z.enum(["pelen", "pol", "trzyczwarte", "el"], {
            message: "Workload is required",
          }),
          contract: z.enum(["uop", "uoz", "uod", "b2b", "uos"], {
            message: "Contract type is required",
          }),
          description: z.string().min(1, "Description is required"),
          benefits: z.string().min(1, "Benefits are required"),
          requirements: z.string().min(1, "Requirements are required"),
          url: z
            .string()
            .min(1, "Application URL or email is required")
            .refine(
              (val) => {
                // Check if it's a valid URL
                try {
                  new URL(val);
                  return true;
                } catch {
                  // Check if it's a valid email
                  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;
                  return emailRegex.test(val);
                }
              },
              {
                message: "Must be a valid URL or email address",
              }
            ),
        })
        .superRefine((data, ctx) => {
          const total =
            (data.description?.length ?? 0) +
            (data.benefits?.length ?? 0) +
            (data.requirements?.length ?? 0);
          if (total > JOBWALL_BODY_MAX_CHARS) {
            ctx.addIssue({
              code: z.ZodIssueCode.custom,
              message: `Combined description, benefits and requirements must be at most ${JOBWALL_BODY_MAX_CHARS} characters`,
              path: ["requirements"],
            });
          }
        })
    )
    .optional(),
  description: z
    .object({
      descr: z
        .string()
        .min(1, "Description is required")
        .max(
          CATALOGUE_DESCR_MAX_CHARS,
          `Must be at most ${CATALOGUE_DESCR_MAX_CHARS} characters`
        ),
      logo_file: z.any().optional(), // File upload
    })
    .refine(
      (data) => {
        // Logo file is required - either a new File or existing file URL
        const hasLogoFile =
          data.logo_file &&
          (data.logo_file instanceof File ||
            typeof data.logo_file === "string");
        return hasLogoFile;
      },
      {
        message: "Catalogue logo is required",
        path: ["logo_file"],
      }
    )
    .superRefine((data, ctx) => {
      if (!(data.logo_file instanceof File)) return;
      const err = validateCatalogueLogoFile(data.logo_file);
      if (err === "format") {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message:
            "Unsupported file format. Allowed logo formats: PNG, JPG, WEBP, SVG.",
          path: ["logo_file"],
        });
      } else if (err === "size") {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: `Logo file is too large. Maximum size is ${CATALOGUE_LOGO_MAX_MB} MB.`,
          path: ["logo_file"],
        });
      }
    })
    .nullable()
    .optional(),
});

export const stage5Schema = z
  .object({
    final_data: z.object({
      el_devices: z.string().max(255, "Electric devices must be 255 characters or less"),
      el_power: z.string().max(255, "Electric power must be 255 characters or less"),
      el_low_power: z.boolean(),
      lunches_declined: z.boolean(),
      no_other_delegates: z.boolean(),
      main_rep_name: z.string(),
      main_rep_surname: z.string(),
      main_rep_phone: z.string(),
      main_rep_attendance: z.enum(["both", "day1", "day2", "none", ""]),
    }),
    lunches: z.array(
      z.object({
        day: z.enum(["day1", "day2"], {
          message: "Day is required",
        }),
        lunch_quantity: z
          .number()
          .min(0, "Lunch quantity must be 0 or greater")
          .max(100, "Lunch quantity must be 100 or less"),
        diet_info: z.string().optional(),
      })
    ),
    pdi: z
      .object({
        tickets_quantity: z
          .number()
          .min(0, "Tickets quantity must be 0 or greater"),
      })
      .nullable()
      .optional(),
    exhibitors: z.array(
      z.object({
        name: z.string(),
        surname: z.string(),
        phone_number: z.string(),
        attendance: z.enum(["both", "day1", "day2", "none", ""]),
      })
    ),
  })
  .superRefine((data, ctx) => {
    const phoneRegex =
      /^[\+]?[(]?[0-9]{1,4}[)]?[-\s\.]?[(]?[0-9]{1,4}[)]?[-\s\.]?[0-9]{1,9}$/;

    const validatePhone = (value: string, path: (string | number)[]) => {
      if (!value.trim()) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Phone number is required",
          path,
        });
        return;
      }
      if (!phoneRegex.test(value)) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Please enter a valid phone number.",
          path,
        });
        return;
      }
      const digitCount = (value.match(/\d/g) || []).length;
      if (digitCount < 7 || digitCount > 15) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Phone number must contain between 7 and 15 digits.",
          path,
        });
      }
    };

    if (!data.final_data.el_low_power) {
      if (!data.final_data.el_devices.trim()) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "List devices separated by commas, or select low power",
          path: ["final_data", "el_devices"],
        });
      }
      if (!data.final_data.el_power.trim()) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Enter total power in watts, or select low power",
          path: ["final_data", "el_power"],
        });
      } else if (!/^\d+$/.test(data.final_data.el_power.trim())) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Power must contain digits only",
          path: ["final_data", "el_power"],
        });
      }
    }

    if (data.final_data.lunches_declined) {
      // lunches cleared in UI
    } else {
      const totalLunches = data.lunches.reduce(
        (sum, lunch) => sum + (lunch.lunch_quantity || 0),
        0
      );
      if (totalLunches < 1) {
        ctx.addIssue({
          code: z.ZodIssueCode.custom,
          message: "Choose lunch orders or select decline lunches",
          path: ["final_data", "lunches_declined"],
        });
      }
    }

    if (!data.final_data.main_rep_name.trim()) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "First name is required",
        path: ["final_data", "main_rep_name"],
      });
    }
    if (!data.final_data.main_rep_surname.trim()) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Last name is required",
        path: ["final_data", "main_rep_surname"],
      });
    }
    validatePhone(data.final_data.main_rep_phone, [
      "final_data",
      "main_rep_phone",
    ]);
    if (
      !data.final_data.main_rep_attendance ||
      !["both", "day1", "day2", "none"].includes(
        data.final_data.main_rep_attendance
      )
    ) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Attendance selection is required",
        path: ["final_data", "main_rep_attendance"],
      });
    }

    if (data.final_data.no_other_delegates) {
      // exhibitors cleared in UI
    } else if (data.exhibitors.length === 0) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "Add delegates or select no other delegates",
        path: ["final_data", "no_other_delegates"],
      });
    } else {
      data.exhibitors.forEach((exhibitor, index) => {
        if (!exhibitor.name.trim()) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "First name is required",
            path: ["exhibitors", index, "name"],
          });
        }
        if (!exhibitor.surname.trim()) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Last name is required",
            path: ["exhibitors", index, "surname"],
          });
        }
        validatePhone(exhibitor.phone_number, [
          "exhibitors",
          index,
          "phone_number",
        ]);
        if (
          !exhibitor.attendance ||
          !["both", "day1", "day2", "none"].includes(exhibitor.attendance)
        ) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "Attendance selection is required",
            path: ["exhibitors", index, "attendance"],
          });
        }
      });
    }

    const mainAttendance = data.final_data.main_rep_attendance;
    const exhibitors = data.final_data.no_other_delegates ? [] : data.exhibitors;

    const coversDay = (
      attendance: string | undefined,
      day: "day1" | "day2"
    ) => {
      if (attendance === "both") return true;
      return attendance === day;
    };

    const countCoverage = (day: "day1" | "day2") => {
      let count = coversDay(mainAttendance, day) ? 1 : 0;
      for (const exhibitor of exhibitors) {
        if (coversDay(exhibitor.attendance, day)) count += 1;
      }
      return count;
    };

    if (
      mainAttendance === "none" &&
      data.final_data.no_other_delegates
    ) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom,
        message: "At least one person must attend each fair day",
        path: ["final_data", "main_rep_attendance"],
      });
    } else if (mainAttendance) {
      for (const day of ["day1", "day2"] as const) {
        if (countCoverage(day) < 1) {
          ctx.addIssue({
            code: z.ZodIssueCode.custom,
            message: "At least one person must attend each fair day",
            path: ["final_data", "main_rep_attendance"],
          });
          break;
        }
      }
    }
  });

export type Stage1FormData = z.infer<typeof stage1Schema>;
export type Stage2FormData = z.infer<typeof stage2Schema>;
export type Stage3FormData = z.infer<typeof stage3Schema>;
export type Stage4FormData = z.infer<typeof stage4Schema>;
export type Stage5FormData = z.infer<typeof stage5Schema>;
